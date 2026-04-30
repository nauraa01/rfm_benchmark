"""
TAHAP 4 - Benchmark Engine
============================
Jalankan 30x eksekusi per query (Q1–Q16) pada Neon dan BigQuery.
Catat: latency, baris hasil, bytes processed, estimasi cost.

Output: results/raw_results.csv
"""

import time
import json
import csv
import os
import traceback
from datetime import datetime

import psycopg2
from google.cloud import bigquery
from google.oauth2 import service_account
from dotenv import load_dotenv

from rfm_queries import ALL_QUERIES

load_dotenv()

# ── Konfigurasi ───────────────────────────────────────────────────────────────
NEON_DSN       = os.getenv("NEON_DSN")
BQ_PROJECT     = os.getenv("BQ_PROJECT")
BQ_DATASET     = os.getenv("BQ_DATASET", "membership_tenant")
BQ_CREDENTIALS = os.getenv("BQ_CREDENTIALS_PATH", "./credentials/gcp-key.json")

N_RUNS         = 30          # jumlah eksekusi per query
WARMUP_RUNS    = 2           # warmup sebelum mulai catat (tidak dimasukkan hasil)
SLEEP_BETWEEN  = 0.5         # detik jeda antar run (hindari rate limit)
RESULTS_DIR    = "./results"

os.makedirs(RESULTS_DIR, exist_ok=True)

# ── BigQuery Cost constants (US region, 2024) ─────────────────────────────────
# On-demand pricing: $6.25 per TB processed
BQ_COST_PER_BYTE = 6.25 / (1024 ** 4)  # $ per byte

# Neon: serverless pricing
# Compute: $0.000016 / compute unit, ~1 CU ≈ 1 vCPU-second
# Storage: $0.000021 / GiB-second
NEON_COMPUTE_RATE = 0.000016   # per CU (compute unit = 1 vCPU-sec)
NEON_STORAGE_GiB  = 0.5        # estimasi storage usage GB

# ── Koneksi helpers ───────────────────────────────────────────────────────────
def get_neon_conn():
    return psycopg2.connect(NEON_DSN, connect_timeout=30)

def get_bq_client():
    creds  = service_account.Credentials.from_service_account_file(BQ_CREDENTIALS)
    return bigquery.Client(project=BQ_PROJECT, credentials=creds)

# ── Neon executor ─────────────────────────────────────────────────────────────
def run_neon_query(sql: str) -> dict:
    """
    Eksekusi 1x query di Neon.
    Return: latency_ms, rows_returned, estimated_cost_usd, error
    """
    result = {
        "latency_ms"     : None,
        "rows_returned"  : None,
        "bytes_processed": None,
        "cost_usd"       : None,
        "error"          : None,
    }
    try:
        conn = get_neon_conn()
        cur  = conn.cursor()

        t0 = time.perf_counter()
        cur.execute(sql)
        rows = cur.fetchall()
        t1 = time.perf_counter()

        latency_ms = (t1 - t0) * 1000
        result["latency_ms"]    = round(latency_ms, 3)
        result["rows_returned"] = len(rows)

        # Neon cost estimasi: compute units ≈ query_time_sec × 1 vCPU
        query_sec = latency_ms / 1000
        result["cost_usd"] = round(query_sec * NEON_COMPUTE_RATE, 8)

        # Dapatkan bytes processed dari EXPLAIN (opsional, lebih akurat)
        try:
            cur.execute(f"EXPLAIN (FORMAT JSON, ANALYZE FALSE) {sql}")
            plan      = cur.fetchone()[0]
            plan_rows = plan[0]["Plan"].get("Plan Rows", 0)
            est_bytes = plan_rows * 200   # ~200 bytes/row estimate
            result["bytes_processed"] = est_bytes
        except Exception:
            result["bytes_processed"] = 0

        cur.close()
        conn.close()

    except Exception as e:
        result["error"] = str(e)

    return result


# ── BigQuery executor ─────────────────────────────────────────────────────────
def format_bq_sql(sql: str) -> str:
    """Replace {project} dan {dataset} placeholder di SQL."""
    return sql.replace("{project}", BQ_PROJECT).replace("{dataset}", BQ_DATASET)


def run_bq_query(sql: str) -> dict:
    """
    Eksekusi 1x query di BigQuery.
    Return: latency_ms, rows_returned, bytes_processed, cost_usd, error
    """
    result = {
        "latency_ms"     : None,
        "rows_returned"  : None,
        "bytes_processed": None,
        "cost_usd"       : None,
        "error"          : None,
    }
    try:
        client  = get_bq_client()
        sql_fmt = format_bq_sql(sql)

        job_config = bigquery.QueryJobConfig(use_query_cache=False)  # matikan cache untuk fairness

        t0  = time.perf_counter()
        job = client.query(sql_fmt, job_config=job_config)
        rows = list(job.result())
        t1  = time.perf_counter()

        latency_ms = (t1 - t0) * 1000
        result["latency_ms"]     = round(latency_ms, 3)
        result["rows_returned"]  = len(rows)
        result["bytes_processed"] = job.total_bytes_processed or 0
        result["cost_usd"]       = round(
            (job.total_bytes_processed or 0) * BQ_COST_PER_BYTE, 8
        )

    except Exception as e:
        result["error"] = str(e)

    return result


# ── Main benchmark loop ───────────────────────────────────────────────────────
def run_benchmark():
    timestamp   = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_file = f"{RESULTS_DIR}/raw_results_{timestamp}.csv"

    fieldnames = [
        "timestamp", "db", "query_id", "query_name", "query_level",
        "run_number", "latency_ms", "rows_returned",
        "bytes_processed", "cost_usd", "is_warmup", "error"
    ]

    total_queries = len(ALL_QUERIES) * 2 * (WARMUP_RUNS + N_RUNS)
    done          = 0

    print("=" * 70)
    print(f"  🚀 RFM Benchmark Engine")
    print(f"     Queries  : {len(ALL_QUERIES)} (Q1–Q16)")
    print(f"     Runs     : {N_RUNS} per query + {WARMUP_RUNS} warmup")
    print(f"     Databases: Neon, BigQuery")
    print(f"     Output   : {output_file}")
    print("=" * 70)

    with open(output_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()

        for q in ALL_QUERIES:
            for db in ["neon", "bigquery"]:
                total_runs = WARMUP_RUNS + N_RUNS
                print(f"\n  [{q['id']}] {q['name']} — {db.upper()}")
                print(f"       {WARMUP_RUNS} warmup + {N_RUNS} benchmark runs")

                latencies = []

                for run_num in range(1, total_runs + 1):
                    is_warmup = run_num <= WARMUP_RUNS
                    label     = "WARMUP" if is_warmup else f"RUN {run_num - WARMUP_RUNS:02d}/{N_RUNS}"

                    if db == "neon":
                        res = run_neon_query(q["neon"])
                    else:
                        res = run_bq_query(q["bigquery"])

                    row = {
                        "timestamp"     : datetime.now().isoformat(),
                        "db"            : db,
                        "query_id"      : q["id"],
                        "query_name"    : q["name"],
                        "query_level"   : q["level"],
                        "run_number"    : 0 if is_warmup else run_num - WARMUP_RUNS,
                        "latency_ms"    : res["latency_ms"],
                        "rows_returned" : res["rows_returned"],
                        "bytes_processed": res["bytes_processed"],
                        "cost_usd"      : res["cost_usd"],
                        "is_warmup"     : is_warmup,
                        "error"         : res["error"],
                    }
                    writer.writerow(row)
                    f.flush()  # tulis langsung, jaga dari crash

                    if not is_warmup and res["latency_ms"]:
                        latencies.append(res["latency_ms"])

                    # Progress
                    status = f"{res['latency_ms']:.0f}ms" if res["latency_ms"] else f"ERROR: {res['error'][:40]}"
                    print(f"       {label}: {status}")

                    time.sleep(SLEEP_BETWEEN)

                    done += 1

                # Mini summary per query-db combo
                if latencies:
                    import statistics
                    avg_ms = statistics.mean(latencies)
                    std_ms = statistics.stdev(latencies) if len(latencies) > 1 else 0
                    print(f"       ✅ avg={avg_ms:.1f}ms  std={std_ms:.1f}ms  min={min(latencies):.1f}ms  max={max(latencies):.1f}ms")

    print(f"\n{'='*70}")
    print(f"  ✅ Benchmark selesai! Total eksekusi: {done}")
    print(f"  📁 Raw results: {output_file}")
    print(f"{'='*70}")
    return output_file


if __name__ == "__main__":
    output_file = run_benchmark()
    print(f"\nLanjut ke: python 05_analysis.py --input {output_file}")

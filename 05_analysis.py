"""
TAHAP 4 - Benchmark Engine
============================
Paper: Comparative Evaluation of Serverless Cloud Databases for
       RFM-Based Customer Segmentation: A Case Study on Jakarta's
       Retail Data using Neon and BigQuery

Jalankan 30x eksekusi per query (Q1–Q16) pada Neon dan BigQuery.
Catat: latency, baris hasil, bytes processed, estimasi cost.

Output: results/raw_results_YYYYMMDD_HHMMSS.csv
"""

import time
import csv
import os
import statistics
import traceback
from datetime import datetime

import psycopg2
from google.cloud import bigquery
from google.oauth2 import service_account
from dotenv import load_dotenv

# ── Import queries dari file 03 ───────────────────────────────────────────────
from rfm_queries import ALL_QUERIES   # pastikan file ini bernama rfm_queries.py

load_dotenv()

# ── Konfigurasi ───────────────────────────────────────────────────────────────
NEON_DSN       = os.getenv("NEON_DSN")
BQ_PROJECT     = os.getenv("BQ_PROJECT",          "thesis-benchmarking-data")
BQ_DATASET     = os.getenv("BQ_DATASET",          "membership_tenant")        # ← dataset baru
BQ_CREDENTIALS = os.getenv("BQ_CREDENTIALS_PATH", "./credentials/gcp-key.json")

N_RUNS         = 30          # jumlah eksekusi benchmark per query
WARMUP_RUNS    = 2           # warmup (tidak dimasukkan ke hasil)
SLEEP_BETWEEN  = 0.5         # detik jeda antar run
RESULTS_DIR    = "./results"

os.makedirs(RESULTS_DIR, exist_ok=True)

# ── Pricing constants ─────────────────────────────────────────────────────────
# BigQuery on-demand: $6.25 per TB processed (us-region, 2024)
BQ_COST_PER_BYTE = 6.25 / (1024 ** 4)   # $ per byte

# Neon serverless compute: $0.000016 per compute unit (1 CU = 1 vCPU-sec)
NEON_COMPUTE_RATE = 0.000016             # $ per vCPU-second

# ── Koneksi helpers ───────────────────────────────────────────────────────────
def get_neon_conn():
    """Buka koneksi baru ke Neon. Koneksi baru per run untuk simulasi real-world."""
    return psycopg2.connect(NEON_DSN, connect_timeout=30)


def get_bq_client():
    """Buat BigQuery client dengan service account credentials."""
    creds = service_account.Credentials.from_service_account_file(BQ_CREDENTIALS)
    return bigquery.Client(project=BQ_PROJECT, credentials=creds)


# ── Neon executor ─────────────────────────────────────────────────────────────
def run_neon_query(sql: str) -> dict:
    """
    Eksekusi 1x query di Neon PostgreSQL.
    Return dict: latency_ms, rows_returned, bytes_processed, cost_usd, error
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

        # Estimasi cost: compute units ≈ query_time_sec × 1 vCPU
        query_sec  = latency_ms / 1000
        result["cost_usd"] = round(query_sec * NEON_COMPUTE_RATE, 8)

        # Estimasi bytes dari EXPLAIN (tidak ANALYZE untuk tidak menjalankan ulang)
        try:
            cur.execute(f"EXPLAIN (FORMAT JSON, ANALYZE FALSE) {sql}")
            plan      = cur.fetchone()[0]
            plan_rows = plan[0]["Plan"].get("Plan Rows", 0)
            result["bytes_processed"] = int(plan_rows * 200)  # ~200 bytes/row estimate
        except Exception:
            result["bytes_processed"] = 0

        cur.close()
        conn.close()

    except Exception as e:
        result["error"] = str(e)[:200]

    return result


# ── BigQuery executor ─────────────────────────────────────────────────────────
def format_bq_sql(sql: str) -> str:
    """Ganti placeholder {project} dan {dataset} di SQL string."""
    return sql.replace("{project}", BQ_PROJECT).replace("{dataset}", BQ_DATASET)


def run_bq_query(sql: str) -> dict:
    """
    Eksekusi 1x query di BigQuery.
    Return dict: latency_ms, rows_returned, bytes_processed, cost_usd, error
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

        # Matikan query cache untuk fairness perbandingan
        job_config = bigquery.QueryJobConfig(use_query_cache=False)

        t0  = time.perf_counter()
        job = client.query(sql_fmt, job_config=job_config)
        rows = list(job.result())
        t1  = time.perf_counter()

        latency_ms = (t1 - t0) * 1000
        result["latency_ms"]      = round(latency_ms, 3)
        result["rows_returned"]   = len(rows)
        result["bytes_processed"] = job.total_bytes_processed or 0
        result["cost_usd"]        = round(
            (job.total_bytes_processed or 0) * BQ_COST_PER_BYTE, 8
        )

    except Exception as e:
        result["error"] = str(e)[:200]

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

    print("=" * 72)
    print("  🚀 RFM Benchmark Engine — Neon vs BigQuery")
    print(f"     Paper   : Comparative Evaluation of Serverless Cloud DBs")
    print(f"     Dataset : {BQ_PROJECT}.{BQ_DATASET}")
    print(f"     Queries : {len(ALL_QUERIES)} (Q1–Q16, 4 complexity levels)")
    print(f"     Runs    : {N_RUNS} per query + {WARMUP_RUNS} warmup")
    print(f"     Output  : {output_file}")
    print("=" * 72)

    total_execs = len(ALL_QUERIES) * 2 * (WARMUP_RUNS + N_RUNS)
    done        = 0

    with open(output_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()

        for q in ALL_QUERIES:
            for db in ["neon", "bigquery"]:
                total_runs = WARMUP_RUNS + N_RUNS
                print(f"\n  [{q['id']}] L{q['level']} — {q['name']} | {db.upper()}")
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
                        "timestamp"      : datetime.now().isoformat(),
                        "db"             : db,
                        "query_id"       : q["id"],
                        "query_name"     : q["name"],
                        "query_level"    : q["level"],
                        "run_number"     : 0 if is_warmup else run_num - WARMUP_RUNS,
                        "latency_ms"     : res["latency_ms"],
                        "rows_returned"  : res["rows_returned"],
                        "bytes_processed": res["bytes_processed"],
                        "cost_usd"       : res["cost_usd"],
                        "is_warmup"      : is_warmup,
                        "error"          : res["error"],
                    }
                    writer.writerow(row)
                    f.flush()  # langsung simpan ke disk per baris (aman dari crash)

                    if not is_warmup and res["latency_ms"] is not None:
                        latencies.append(res["latency_ms"])

                    # Tampilkan progress per run
                    if res["latency_ms"] is not None:
                        cost_str = f"  cost=${res['cost_usd']:.6f}" if res["cost_usd"] else ""
                        status   = f"{res['latency_ms']:.0f}ms{cost_str}"
                    else:
                        status = f"ERROR: {str(res['error'])[:50]}"
                    print(f"       {label}: {status}")

                    time.sleep(SLEEP_BETWEEN)
                    done += 1

                # Mini summary per query-db
                if latencies:
                    avg_ms = statistics.mean(latencies)
                    std_ms = statistics.stdev(latencies) if len(latencies) > 1 else 0.0
                    cv_pct = (std_ms / avg_ms * 100) if avg_ms > 0 else 0
                    print(f"       ✅ avg={avg_ms:.1f}ms  std={std_ms:.1f}ms  "
                          f"CV={cv_pct:.1f}%  min={min(latencies):.1f}ms  max={max(latencies):.1f}ms")

    print(f"\n{'='*72}")
    print(f"  ✅ Benchmark selesai!")
    print(f"     Total eksekusi : {done}")
    print(f"     Raw results    : {output_file}")
    print(f"{'='*72}")
    return output_file


if __name__ == "__main__":
    output_file = run_benchmark()
    print(f"\n➡️  Lanjut ke: python 05_analysis.py --input {output_file}")
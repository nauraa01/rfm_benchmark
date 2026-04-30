"""
TAHAP 2 - Setup Koneksi & Upload Data ke Neon + BigQuery
=========================================================
Struktur relasi (5 tabel):
  tenant → member → transaction → transaction_detail
                    product  >──── transaction_detail

Target database:
  - Neon      : Serverless PostgreSQL
  - BigQuery  : thesis-benchmarking-data / membership_tenant

Jalankan SETELAH 01_generate_dataset.py
"""

import os
import time
import psycopg2
import pandas as pd
from google.cloud import bigquery
from google.oauth2 import service_account
from dotenv import load_dotenv

load_dotenv()

# ════════════════════════════════════════════════════════════════════════════
# KONFIGURASI — isi di file .env
# ════════════════════════════════════════════════════════════════════════════
#
#   NEON_DSN=postgresql://user:password@ep-xxx.ap-southeast-1.aws.neon.tech/neondb?sslmode=require
#   BQ_PROJECT=thesis-benchmarking-data
#   BQ_DATASET=membership_tenant
#   BQ_CREDENTIALS_PATH=./credentials/gcp-key.json
#
# ════════════════════════════════════════════════════════════════════════════

NEON_DSN       = os.getenv("NEON_DSN")
BQ_PROJECT     = os.getenv("BQ_PROJECT",          "thesis-benchmarking-data")
BQ_DATASET     = os.getenv("BQ_DATASET",          "membership_tenant")
BQ_CREDENTIALS = os.getenv("BQ_CREDENTIALS_PATH", "./credentials/gcp-key.json")
DATA_DIR       = "./data"


# ════════════════════════════════════════════════════════════════════════════
# NEON HELPERS
# ════════════════════════════════════════════════════════════════════════════
def get_neon_conn():
    conn = psycopg2.connect(NEON_DSN, connect_timeout=30)
    conn.autocommit = True
    return conn

def test_neon():
    print("🔌 Testing Neon connection...")
    try:
        conn = get_neon_conn()
        cur  = conn.cursor()
        cur.execute("SELECT version();")
        ver = cur.fetchone()[0]
        print(f"   ✅ Connected!  {ver[:55]}...")
        conn.close()
        return True
    except Exception as e:
        print(f"   ❌ Neon gagal: {e}")
        return False


# ════════════════════════════════════════════════════════════════════════════
# BIGQUERY HELPERS
# ════════════════════════════════════════════════════════════════════════════
def get_bq_client():
    creds = service_account.Credentials.from_service_account_file(BQ_CREDENTIALS)
    return bigquery.Client(project=BQ_PROJECT, credentials=creds)

def test_bigquery():
    print("🔌 Testing BigQuery connection...")
    try:
        client = get_bq_client()
        list(client.query("SELECT 1 AS ping").result())
        print(f"   ✅ Connected!  project=[{BQ_PROJECT}]  dataset=[{BQ_DATASET}]")
        return True
    except Exception as e:
        print(f"   ❌ BigQuery gagal: {e}")
        return False


# ════════════════════════════════════════════════════════════════════════════
# DDL NEON — 5 tabel + FK + index
# ════════════════════════════════════════════════════════════════════════════
NEON_DDL = """
-- Bersihkan tabel lama (urutan child → parent karena ada FK)
DROP TABLE IF EXISTS transaction_detail CASCADE;
DROP TABLE IF EXISTS transaction        CASCADE;
DROP TABLE IF EXISTS product            CASCADE;
DROP TABLE IF EXISTS member             CASCADE;
DROP TABLE IF EXISTS tenant             CASCADE;

-- ── 1. TENANT ──────────────────────────────────────────────────────────────
CREATE TABLE tenant (
    tenant_id      VARCHAR(6)    PRIMARY KEY,
    tenant_name    VARCHAR(100)  NOT NULL,
    tenant_type    VARCHAR(50),
    city           VARCHAR(50),
    district       VARCHAR(60),
    email          VARCHAR(100),
    phone          VARCHAR(20),
    join_date      DATE,
    is_active      BOOLEAN       DEFAULT TRUE,
    commission_pct NUMERIC(4,2)
);

-- ── 2. MEMBER ──────────────────────────────────────────────────────────────
CREATE TABLE member (
    member_id    VARCHAR(9)    PRIMARY KEY,
    tenant_id    VARCHAR(6)    NOT NULL REFERENCES tenant(tenant_id),
    member_name  VARCHAR(100),
    email        VARCHAR(100),
    phone        VARCHAR(20),
    city         VARCHAR(50),
    district     VARCHAR(60),
    age          INTEGER,
    gender       CHAR(1),
    join_date    DATE,
    is_active    BOOLEAN       DEFAULT TRUE,
    tier         VARCHAR(20),
    total_points INTEGER       DEFAULT 0
);

-- ── 3. PRODUCT ─────────────────────────────────────────────────────────────
CREATE TABLE product (
    product_id    VARCHAR(8)    PRIMARY KEY,
    product_name  VARCHAR(100)  NOT NULL,
    category      VARCHAR(50),
    brand         VARCHAR(50),
    base_price    BIGINT,
    cost_price    BIGINT,
    weight_gram   INTEGER,
    stock         INTEGER       DEFAULT 0,
    is_active     BOOLEAN       DEFAULT TRUE
);

-- ── 4. TRANSACTION ─────────────────────────────────────────────────────────
CREATE TABLE transaction (
    transaction_id   VARCHAR(11)   PRIMARY KEY,
    tenant_id        VARCHAR(6)    NOT NULL REFERENCES tenant(tenant_id),
    member_id        VARCHAR(9)    NOT NULL REFERENCES member(member_id),
    transaction_date TIMESTAMP     NOT NULL,
    total_amount     BIGINT        NOT NULL,
    total_qty        INTEGER,
    payment_method   VARCHAR(30),
    channel          VARCHAR(30),
    status           VARCHAR(20),
    discount_amount  BIGINT        DEFAULT 0,
    delivery_days    INTEGER,
    is_weekend       BOOLEAN
);

-- ── 5. TRANSACTION_DETAIL ──────────────────────────────────────────────────
CREATE TABLE transaction_detail (
    detail_id       VARCHAR(11)   PRIMARY KEY,
    transaction_id  VARCHAR(11)   NOT NULL REFERENCES transaction(transaction_id),
    product_id      VARCHAR(8)    NOT NULL REFERENCES product(product_id),
    product_name    VARCHAR(100),
    category        VARCHAR(50),
    quantity        INTEGER       NOT NULL,
    unit_price      BIGINT        NOT NULL,
    discount_pct    NUMERIC(5,1)  DEFAULT 0,
    subtotal        BIGINT        NOT NULL
);

-- ── INDEX untuk RFM & analytic queries ────────────────────────────────────
CREATE INDEX idx_member_tenant        ON member(tenant_id);
CREATE INDEX idx_member_tier          ON member(tier);
CREATE INDEX idx_trx_member           ON transaction(member_id);
CREATE INDEX idx_trx_tenant           ON transaction(tenant_id);
CREATE INDEX idx_trx_date             ON transaction(transaction_date);
CREATE INDEX idx_trx_status           ON transaction(status);
CREATE INDEX idx_detail_transaction   ON transaction_detail(transaction_id);
CREATE INDEX idx_detail_product       ON transaction_detail(product_id);
CREATE INDEX idx_detail_category      ON transaction_detail(category);
"""


def setup_neon_schema():
    print("🏗️  Setting up Neon schema...")
    conn = get_neon_conn()
    cur  = conn.cursor()
    cur.execute(NEON_DDL)
    print("   ✅ 5 tabel dibuat + FK constraints + 9 index")
    conn.close()


def upload_to_neon():
    """Upload CSV ke Neon via COPY — urutan harus parent dulu (FK)."""
    conn = get_neon_conn()
    cur  = conn.cursor()

    # Urutan wajib: parent sebelum child
    tables = ["tenant", "member", "product", "transaction", "transaction_detail"]
    for tbl in tables:
        path = f"{DATA_DIR}/{tbl}.csv"
        print(f"   📤 {tbl:<22}", end=" ", flush=True)
        t0 = time.time()
        with open(path, "r", encoding="utf-8") as f:
            next(f)  # skip header baris pertama
            cur.copy_expert(f"COPY {tbl} FROM STDIN WITH CSV", f)
        conn.commit()
        # hitung baris
        cur.execute(f"SELECT COUNT(*) FROM {tbl}")
        n_rows = cur.fetchone()[0]
        print(f"✅  {n_rows:>10,} rows  ({time.time()-t0:.1f}s)")

    conn.close()
    print("   🎉 Semua data berhasil diupload ke Neon!\n")


# ════════════════════════════════════════════════════════════════════════════
# BIGQUERY SCHEMAS
# ════════════════════════════════════════════════════════════════════════════
BQ_SCHEMAS = {
    "tenant": [
        bigquery.SchemaField("tenant_id",      "STRING",  mode="REQUIRED"),
        bigquery.SchemaField("tenant_name",    "STRING"),
        bigquery.SchemaField("tenant_type",    "STRING"),
        bigquery.SchemaField("city",           "STRING"),
        bigquery.SchemaField("district",       "STRING"),
        bigquery.SchemaField("email",          "STRING"),
        bigquery.SchemaField("phone",          "STRING"),
        bigquery.SchemaField("join_date",      "DATE"),
        bigquery.SchemaField("is_active",      "BOOLEAN"),
        bigquery.SchemaField("commission_pct", "FLOAT"),
    ],
    "member": [
        bigquery.SchemaField("member_id",    "STRING",  mode="REQUIRED"),
        bigquery.SchemaField("tenant_id",    "STRING",  mode="REQUIRED"),
        bigquery.SchemaField("member_name",  "STRING"),
        bigquery.SchemaField("email",        "STRING"),
        bigquery.SchemaField("phone",        "STRING"),
        bigquery.SchemaField("city",         "STRING"),
        bigquery.SchemaField("district",     "STRING"),
        bigquery.SchemaField("age",          "INTEGER"),
        bigquery.SchemaField("gender",       "STRING"),
        bigquery.SchemaField("join_date",    "DATE"),
        bigquery.SchemaField("is_active",    "BOOLEAN"),
        bigquery.SchemaField("tier",         "STRING"),
        bigquery.SchemaField("total_points", "INTEGER"),
    ],
    "product": [
        bigquery.SchemaField("product_id",   "STRING",  mode="REQUIRED"),
        bigquery.SchemaField("product_name", "STRING"),
        bigquery.SchemaField("category",     "STRING"),
        bigquery.SchemaField("brand",        "STRING"),
        bigquery.SchemaField("base_price",   "INTEGER"),
        bigquery.SchemaField("cost_price",   "INTEGER"),
        bigquery.SchemaField("weight_gram",  "INTEGER"),
        bigquery.SchemaField("stock",        "INTEGER"),
        bigquery.SchemaField("is_active",    "BOOLEAN"),
    ],
    "transaction": [
        bigquery.SchemaField("transaction_id",   "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("tenant_id",        "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("member_id",        "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("transaction_date", "TIMESTAMP"),
        bigquery.SchemaField("total_amount",     "INTEGER"),
        bigquery.SchemaField("total_qty",        "INTEGER"),
        bigquery.SchemaField("payment_method",   "STRING"),
        bigquery.SchemaField("channel",          "STRING"),
        bigquery.SchemaField("status",           "STRING"),
        bigquery.SchemaField("discount_amount",  "INTEGER"),
        bigquery.SchemaField("delivery_days",    "INTEGER"),
        bigquery.SchemaField("is_weekend",       "BOOLEAN"),
    ],
    "transaction_detail": [
        bigquery.SchemaField("detail_id",      "STRING",  mode="REQUIRED"),
        bigquery.SchemaField("transaction_id", "STRING",  mode="REQUIRED"),
        bigquery.SchemaField("product_id",     "STRING",  mode="REQUIRED"),
        bigquery.SchemaField("product_name",   "STRING"),
        bigquery.SchemaField("category",       "STRING"),
        bigquery.SchemaField("quantity",       "INTEGER"),
        bigquery.SchemaField("unit_price",     "INTEGER"),
        bigquery.SchemaField("discount_pct",   "FLOAT"),
        bigquery.SchemaField("subtotal",       "INTEGER"),
    ],
}


def setup_bigquery_dataset():
    print("🏗️  Setting up BigQuery dataset...")
    client  = get_bq_client()
    dataset = bigquery.Dataset(f"{BQ_PROJECT}.{BQ_DATASET}")
    dataset.location = "asia-southeast1"
    client.create_dataset(dataset, exists_ok=True)
    print(f"   ✅ Dataset [{BQ_PROJECT}.{BQ_DATASET}] siap")


def upload_to_bigquery():
    client = get_bq_client()
    setup_bigquery_dataset()

    # Urutan: parent dulu (BigQuery tidak enforce FK tapi tetap rapi)
    tables = ["tenant", "member", "product", "transaction", "transaction_detail"]
    for tbl in tables:
        path      = f"{DATA_DIR}/{tbl}.csv"
        table_ref = f"{BQ_PROJECT}.{BQ_DATASET}.{tbl}"
        print(f"   📤 {tbl:<22}", end=" ", flush=True)
        t0 = time.time()
        job_config = bigquery.LoadJobConfig(
            schema            = BQ_SCHEMAS[tbl],
            source_format     = bigquery.SourceFormat.CSV,
            skip_leading_rows = 1,
            write_disposition = bigquery.WriteDisposition.WRITE_TRUNCATE,
        )
        with open(path, "rb") as f:
            job = client.load_table_from_file(f, table_ref, job_config=job_config)
        job.result()
        tbl_obj = client.get_table(table_ref)
        print(f"✅  {tbl_obj.num_rows:>10,} rows  ({time.time()-t0:.1f}s)")

    print("   🎉 Semua data berhasil diupload ke BigQuery!\n")


# ════════════════════════════════════════════════════════════════════════════
# MAIN
# ════════════════════════════════════════════════════════════════════════════
if __name__ == "__main__":
    print("=" * 60)
    print("  TAHAP 2 — Database Setup & Data Upload")
    print("  Relasi: tenant → member → transaction → transaction_detail")
    print("                   product >──── transaction_detail")
    print("=" * 60 + "\n")

    # Test koneksi dulu sebelum lanjut
    neon_ok = test_neon()
    bq_ok   = test_bigquery()

    if not neon_ok or not bq_ok:
        print("\n❌ Cek koneksi dulu. Pastikan .env sudah diisi dengan benar.")
        exit(1)

    print()

    # ── Upload ke Neon ────────────────────────────────────────────────────
    print("── NEON (PostgreSQL Serverless) ──────────────────────")
    setup_neon_schema()
    upload_to_neon()

    # ── Upload ke BigQuery ────────────────────────────────────────────────
    print("── BIGQUERY (thesis-benchmarking-data) ───────────────")
    upload_to_bigquery()

    print("=" * 60)
    print("  ✅ TAHAP 2 selesai! Lanjut ke 03_queries.py")
    print("=" * 60)
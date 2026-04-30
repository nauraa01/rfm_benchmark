# RFM Benchmark: Neon vs BigQuery
## Comparative Evaluation of Serverless Cloud Databases for RFM-Based Customer Segmentation

---

## Struktur Project

```
rfm_benchmark/
├── 01_generate_dataset.py   # Generate synthetic Jakarta retail data
├── 02_setup_databases.py    # Upload data ke Neon & BigQuery
├── 03_rfm_queries.py        # 16 RFM queries (Q1-Q16)
├── 04_benchmark_engine.py   # Jalankan 30x eksekusi per query
├── 05_analysis.py           # Analisis statistik & export hasil
├── requirements.txt
├── .env.example             # Template konfigurasi
├── data/                    # Output CSV dari step 1
├── results/                 # Output benchmark & analisis
│   └── figures/             # Grafik matplotlib
└── credentials/             # GCP service account JSON (jangan di-commit!)
```

---

## Step-by-Step Guide

### 0. Prerequisites

```bash
python -m venv venv
source venv/bin/activate          # Linux/Mac
# venv\Scripts\activate           # Windows

pip install -r requirements.txt
```

### 1. Setup Credentials

```bash
cp .env.example .env
# Edit .env dengan credentials Neon dan GCP kamu
```

**Neon:**
1. Buat akun di https://neon.tech (free tier sudah cukup)
2. Buat project baru
3. Copy connection string ke `NEON_DSN`

**Google BigQuery:**
1. Buat GCP project di https://console.cloud.google.com
2. Aktifkan BigQuery API
3. Buat Service Account dengan role: `BigQuery Data Editor` + `BigQuery Job User`
4. Download JSON key → simpan di `./credentials/gcp-key.json`
5. Isi `BQ_PROJECT` dengan project ID kamu

### 2. Generate Dataset

```bash
python 01_generate_dataset.py
```

Output di folder `./data/`:
- `customers.csv` → 10.000 pelanggan Jakarta
- `products.csv`  → 500 produk
- `orders.csv`    → 150.000 transaksi
- `order_items.csv` → ~375.000 baris

### 3. Upload ke Kedua Database

```bash
python 02_setup_databases.py
```

Script ini akan:
- Test koneksi Neon & BigQuery
- Buat schema + index di Neon
- Buat dataset di BigQuery
- Upload semua CSV

### 4. Preview Queries (opsional)

```bash
python 03_rfm_queries.py
```

Menampilkan daftar 16 query beserta kompleksitasnya.

### 5. Jalankan Benchmark

```bash
python 04_benchmark_engine.py
```

Durasi estimasi: **60-120 menit** (16 query × 2 DB × 32 runs)

Output: `results/raw_results_YYYYMMDD_HHMMSS.csv`

Bisa di-interrupt dan dilanjutkan — hasil tiap run langsung tersimpan ke CSV.

### 6. Analisis Statistik

```bash
# Otomatis pakai file terbaru:
python 05_analysis.py

# Atau tentukan file spesifik:
python 05_analysis.py --input results/raw_results_20240101_120000.csv
```

Output:
- `results/summary_stats.csv` → semua metrik statistik
- `results/cost_analysis.csv` → perbandingan cost
- `results/paper_table.csv`   → tabel siap masuk paper
- `results/figures/`          → 5 grafik (PNG, 150 DPI)

---

## Desain Eksperimen

### 16 Query RFM (Q1–Q16)

| Level | Query | Deskripsi |
|-------|-------|-----------|
| L1 (Simple) | Q1-Q4 | Single-table aggregation |
| L2 (Join) | Q5-Q8 | Multi-table JOIN + GROUP BY |
| L3 (Window) | Q9-Q12 | Window functions + subqueries |
| L4 (Full RFM) | Q13-Q16 | CTE bertingkat + full RFM scoring |

### Protokol Benchmark

- **30 eksekusi** per query per database
- **2 warmup runs** (tidak dihitung) untuk eliminasi cold start
- **0.5 detik** jeda antar run
- **Query cache dimatikan** di BigQuery (fair comparison)
- **Koneksi baru** per eksekusi di Neon (simulasi real-world)

### Metrik yang Diukur

| Metrik | Neon | BigQuery |
|--------|------|----------|
| Latency (ms) | wall-clock time | wall-clock time |
| Cost (USD) | compute units × rate | bytes processed × rate |
| Rows returned | cursor.fetchall() | job.result() |
| Bytes processed | EXPLAIN estimate | job.total_bytes_processed |

### Analisis Statistik

- **Deskriptif**: mean, median, std, CV, min, max
- **CI**: Bootstrap 95% (2000 iterasi)
- **Inferensial**: Mann-Whitney U test (non-parametric)
- **Effect size**: Cohen's d

---

## Referensi Pricing (2024)

| Database | Metric | Rate |
|----------|--------|------|
| Neon | Compute | $0.000016/CU (1 CU = 1 vCPU-sec) |
| Neon | Storage | $0.000021/GiB-hour |
| BigQuery | Query | $6.25/TB processed |
| BigQuery | Storage | $0.02/GB/month |

---

## Untuk Paper

File `results/paper_table.csv` berisi kolom:
- Query ID, Name, Level
- Neon μ(ms), Neon σ(ms)
- BigQuery μ(ms), BigQuery σ(ms)
- 95% CI
- p-value (Mann-Whitney U)
- Cohen's d + interpretasi effect size
- Cost comparison (USD)

Grafik di `results/figures/`:
1. `fig1_latency_heatmap.png` → Heatmap latency
2. `fig2_boxplot_by_level.png` → Distribusi per level kompleksitas
3. `fig3_cost_comparison.png` → Perbandingan cost
4. `fig4_latency_trend.png` → Tren Q1→Q16 dengan 95% CI
5. `fig5_significance.png` → p-value & Cohen's d

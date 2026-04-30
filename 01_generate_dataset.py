"""
TAHAP 1 - Generate Synthetic Jakarta Retail Dataset
=====================================================
Paper: Comparative Evaluation of Serverless Cloud Databases for
       RFM-Based Customer Segmentation

Struktur Relasi (5 Tabel):
  tenant               → master merchant/penyewa platform
  member               → pelanggan per tenant          [FK → tenant]
  product              → master produk & kategori
  transaction          → header transaksi              [FK → tenant, member]
  transaction_detail   → baris item per transaksi      [FK → transaction, product]

Ukuran Dataset:
  - 20        tenants
  - 50.000    members
  - 500       products
  - 1.000.000 transactions
  - ~2.500.000 transaction_details

Dataset realistis untuk Jakarta:
  - Nama pelanggan Indonesia
  - Wilayah Jakarta (Pusat, Utara, Selatan, Timur, Barat, Kepulauan)
  - Kategori produk retail Indonesia
  - Rentang transaksi: 2022-01-01 s/d 2024-06-30
"""

import pandas as pd
import numpy as np
import random
from datetime import datetime, timedelta
import os

# ── Seed untuk reproducibility ───────────────────────────────────────────────
SEED = 42
random.seed(SEED)
np.random.seed(SEED)

# ── Konfigurasi ukuran dataset ────────────────────────────────────────────────
NUM_TENANTS      = 20
NUM_MEMBERS      = 50_000
NUM_PRODUCTS     = 500
NUM_TRANSACTIONS = 1_000_000
DATE_START       = datetime(2022, 1, 1)
DATE_END         = datetime(2024, 6, 30)
OUTPUT_DIR       = "./data"
CHUNK_SIZE       = 50_000   # flush ke disk setiap N transaksi (hemat RAM)

os.makedirs(OUTPUT_DIR, exist_ok=True)

# ════════════════════════════════════════════════════════════════════════════
# MASTER DATA INDONESIA
# ════════════════════════════════════════════════════════════════════════════
FIRST_NAMES = [
    "Budi","Siti","Ahmad","Dewi","Rizki","Nadia","Andi","Rina","Fahmi","Putri",
    "Dika","Lestari","Agus","Fitriani","Hendra","Wulandari","Irfan","Yuliana",
    "Bagas","Ayu","Doni","Citra","Eko","Hasna","Galih","Intan","Joko","Kartika",
    "Kevin","Layla","Maulana","Mega","Naufal","Octa","Pandu","Qonita","Rafi",
    "Salsa","Taufik","Ulfa","Vino","Winda","Xander","Yasmin","Zahra","Arif",
    "Bella","Candra","Desy","Edwin","Feby","Gilang","Hani","Ivan","Julia"
]
LAST_NAMES = [
    "Santoso","Wijaya","Kusuma","Permata","Setiawan","Rahardjo","Utama",
    "Prasetyo","Hidayat","Nugroho","Saputra","Laksana","Wahyu","Purnomo",
    "Susanto","Hartono","Gunawan","Tanaka","Sutrisno","Firmansyah","Halim",
    "Salim","Kurniawan","Budiman","Haryanto","Wibowo","Soetopo","Putra",
    "Aditya","Surya","Cahyadi","Darmawan","Erianto","Fauzi","Ginting"
]
JAKARTA_AREAS = {
    "Jakarta Pusat"    : ["Gambir","Sawah Besar","Kemayoran","Senen","Cempaka Putih","Menteng","Tanah Abang","Johar Baru"],
    "Jakarta Utara"    : ["Penjaringan","Pademangan","Tanjung Priok","Koja","Cilincing","Kelapa Gading","Pulo Gadung"],
    "Jakarta Selatan"  : ["Tebet","Setiabudi","Mampang Prapatan","Pasar Minggu","Cilandak","Pesanggrahan","Kebayoran Lama","Kebayoran Baru","Jagakarsa","Pancoran"],
    "Jakarta Timur"    : ["Matraman","Pulogadung","Jatinegara","Duren Sawit","Cakung","Kramat Jati","Pasar Rebo","Ciracas","Cipayung","Makasar"],
    "Jakarta Barat"    : ["Tambora","Taman Sari","Grogol Petamburan","Palmerah","Kebon Jeruk","Kembangan","Cengkareng","Kalideres"],
    "Kepulauan Seribu" : ["Pulau Seribu Utara","Pulau Seribu Selatan"],
}
TENANT_TYPES = [
    "Supermarket","Fashion Store","Electronics","F&B",
    "Health & Beauty","Sport Shop","Automotive","General Store"
]
PRODUCT_CATEGORIES = {
    "Elektronik"        : ["Smartphone","Laptop","Tablet","Headphone","Smartwatch","Power Bank","Kabel Data","Speaker Bluetooth","Kamera","Printer"],
    "Fashion Pria"      : ["Kemeja","Celana Chino","Sepatu Sneakers","Dompet","Ikat Pinggang","Kaos Polo","Jaket","Topi","Kacamata","Tas Ransel"],
    "Fashion Wanita"    : ["Dress","Blouse","Celana Kulot","Sepatu Heels","Tas Tote","Jilbab","Rok Midi","Sandal","Cardigan","Perhiasan"],
    "Makanan & Minuman" : ["Kopi Sachet","Mie Instan","Snack Keripik","Minuman Energi","Beras Premium","Minyak Goreng","Gula Pasir","Susu UHT","Teh Celup","Saus Sambal"],
    "Perawatan Diri"    : ["Shampo","Sabun Mandi","Pasta Gigi","Pelembab Wajah","Deodoran","Masker Wajah","Sunscreen","Serum","Parfum","Hand Cream"],
    "Rumah Tangga"      : ["Panci","Wajan","Tempat Makan","Bantal","Selimut","Rak Serbaguna","Ember","Sapu Lantai","Dispenser","Cermin"],
    "Olahraga"          : ["Sepatu Lari","Jersey Futsal","Raket Badminton","Matras Yoga","Dumbbell","Tas Gym","Kaos Olahraga","Celana Jogger","Helm Sepeda","Skipping Rope"],
    "Otomotif"          : ["Oli Mesin","Ban Motor","Helm SNI","Sarung Tangan Motor","Kaca Spion","Charger Motor","Wiper Mobil","Parfum Mobil","Karpet Mobil","Kunci L Set"],
}
PRICE_MAP = {
    "Elektronik"        : (150_000, 15_000_000),
    "Fashion Pria"      : (50_000,    800_000),
    "Fashion Wanita"    : (50_000,  1_200_000),
    "Makanan & Minuman" : (5_000,     200_000),
    "Perawatan Diri"    : (15_000,    500_000),
    "Rumah Tangga"      : (20_000,    800_000),
    "Olahraga"          : (30_000,  1_500_000),
    "Otomotif"          : (15_000,  1_000_000),
}
BRANDS          = [f"Brand{i}" for i in range(1, 31)]
PAYMENT_METHODS = ["Transfer Bank","GoPay","OVO","Dana","ShopeePay","Kartu Kredit","COD","Kartu Debit","LinkAja","QRIS"]
CHANNELS        = ["Mobile App","Website","WhatsApp","Marketplace","In-Store","Social Media"]
TENANT_PREFIXES = ["Maju","Jaya","Sejahtera","Makmur","Berkah","Indah","Lestari","Karya","Prima","Sukses"]

# ════════════════════════════════════════════════════════════════════════════
# HELPER FUNCTIONS
# ════════════════════════════════════════════════════════════════════════════
def random_name():
    return f"{random.choice(FIRST_NAMES)} {random.choice(LAST_NAMES)}"

def random_jakarta_location():
    city = random.choices(
        list(JAKARTA_AREAS.keys()),
        weights=[20, 15, 25, 22, 17, 1], k=1
    )[0]
    return city, random.choice(JAKARTA_AREAS[city])

def random_date(start, end):
    delta = end - start
    return start + timedelta(
        days=random.randint(0, delta.days),
        hours=random.randint(0, 23),
        minutes=random.randint(0, 59)
    )

def seasonal_discount(month):
    """Diskon musiman berdasarkan bulan belanja."""
    if month == 4:             # Ramadan / Lebaran
        return random.uniform(0.10, 0.30)
    elif month in [1, 6, 12]:  # Tahun Baru, Mid-Year Sale, Natal
        return random.uniform(0.05, 0.25)
    return 0.0

# ════════════════════════════════════════════════════════════════════════════
# 1. TENANT
# ════════════════════════════════════════════════════════════════════════════
print("⏳ [1/5] Generating tenants...")
tenants = []
for i in range(1, NUM_TENANTS + 1):
    city, district = random_jakarta_location()
    tenants.append({
        "tenant_id"     : f"TNT{i:03d}",
        "tenant_name"   : f"Toko {random.choice(TENANT_PREFIXES)} {i}",
        "tenant_type"   : random.choice(TENANT_TYPES),
        "city"          : city,
        "district"      : district,
        "email"         : f"tenant{i}@retail.id",
        "phone"         : f"021{random.randint(1000000, 9999999)}",
        "join_date"     : random_date(datetime(2018,1,1), datetime(2021,12,31)).date(),
        "is_active"     : random.choices([True, False], weights=[95, 5])[0],
        "commission_pct": round(random.uniform(1.5, 5.0), 2),
    })

df_tenants = pd.DataFrame(tenants)
df_tenants.to_csv(f"{OUTPUT_DIR}/tenant.csv", index=False)
print(f"   ✅ {len(df_tenants):,} tenants  →  {OUTPUT_DIR}/tenant.csv")

# ════════════════════════════════════════════════════════════════════════════
# 2. MEMBER
# ════════════════════════════════════════════════════════════════════════════
print("⏳ [2/5] Generating members...")
tenant_ids = df_tenants["tenant_id"].tolist()
members = []
for i in range(1, NUM_MEMBERS + 1):
    city, district = random_jakarta_location()
    age = int(np.clip(np.random.normal(35, 10), 18, 70))
    members.append({
        "member_id"   : f"MBR{i:06d}",
        "tenant_id"   : random.choice(tenant_ids),   # FK → tenant
        "member_name" : random_name(),
        "email"       : f"member{i}@example.com",
        "phone"       : f"08{random.randint(10,99)}{random.randint(10000000, 99999999)}",
        "city"        : city,
        "district"    : district,
        "age"         : age,
        "gender"      : random.choices(["M","F"], weights=[55, 45])[0],
        "join_date"   : random_date(datetime(2018,1,1), datetime(2022,12,31)).date(),
        "is_active"   : random.choices([True, False], weights=[85, 15])[0],
        "tier"        : random.choices(["Bronze","Silver","Gold","Platinum"], weights=[40,30,20,10])[0],
        "total_points": random.randint(0, 50_000),
    })

df_members = pd.DataFrame(members)
df_members.to_csv(f"{OUTPUT_DIR}/member.csv", index=False)
print(f"   ✅ {len(df_members):,} members  →  {OUTPUT_DIR}/member.csv")

# ════════════════════════════════════════════════════════════════════════════
# 3. PRODUCT  ← tabel mandiri, tersimpan ke CSV
# ════════════════════════════════════════════════════════════════════════════
print("⏳ [3/5] Generating products...")
products = []
pid = 1

# Base products dari setiap kategori
for category, items in PRODUCT_CATEGORIES.items():
    for item in items:
        lo, hi     = PRICE_MAP[category]
        base_price = random.randint(lo, hi)
        products.append({
            "product_id"  : f"PRD{pid:04d}",
            "product_name": item,
            "category"    : category,
            "brand"       : random.choice(BRANDS),
            "base_price"  : base_price,
            "cost_price"  : int(base_price * random.uniform(0.40, 0.65)),
            "weight_gram" : random.randint(100, 5000),
            "stock"       : random.randint(0, 500),
            "is_active"   : random.choices([True, False], weights=[92, 8])[0],
        })
        pid += 1

# Tambah varian produk hingga total 500
while len(products) < NUM_PRODUCTS:
    base = random.choice(products[:80])
    bp   = int(base["base_price"] * random.uniform(0.8, 1.2))
    products.append({
        "product_id"  : f"PRD{pid:04d}",
        "product_name": base["product_name"] + f" Var{pid}",
        "category"    : base["category"],
        "brand"       : random.choice(BRANDS),
        "base_price"  : bp,
        "cost_price"  : int(bp * random.uniform(0.40, 0.65)),
        "weight_gram" : random.randint(100, 5000),
        "stock"       : random.randint(0, 500),
        "is_active"   : random.choices([True, False], weights=[92, 8])[0],
    })
    pid += 1

df_products = pd.DataFrame(products[:NUM_PRODUCTS])
df_products.to_csv(f"{OUTPUT_DIR}/product.csv", index=False)
print(f"   ✅ {len(df_products):,} products  →  {OUTPUT_DIR}/product.csv")

# ════════════════════════════════════════════════════════════════════════════
# 4. TRANSACTION + 5. TRANSACTION_DETAIL
# ════════════════════════════════════════════════════════════════════════════
print(f"⏳ [4/5 & 5/5] Generating {NUM_TRANSACTIONS:,} transactions + details...")
print(f"         (chunk {CHUNK_SIZE:,} — progress per chunk)\n")

member_ids    = df_members["member_id"].tolist()
member_tenant = dict(zip(df_members["member_id"], df_members["tenant_id"]))
product_list  = df_products.to_dict("records")   # akses lebih cepat dari iterrows

# Power-law: sebagian kecil member belanja sangat sering (pola realistis)
freq_weights  = np.random.pareto(1.5, NUM_MEMBERS) + 1
freq_weights /= freq_weights.sum()

transactions        = []
transaction_details = []
detail_counter      = 1

for trx_idx in range(NUM_TRANSACTIONS):
    member_id = np.random.choice(member_ids, p=freq_weights)
    tenant_id = member_tenant[member_id]
    trx_date  = random_date(DATE_START, DATE_END)
    disc      = seasonal_discount(trx_date.month)

    num_items    = random.choices([1,2,3,4,5], weights=[40,30,15,10,5])[0]
    sel_products = random.sample(product_list, num_items)

    trx_total = 0
    trx_qty   = 0

    for prod in sel_products:
        qty        = random.randint(1, 5)
        unit_price = int(round(prod["base_price"] * (1 - disc) / 500) * 500)
        subtotal   = qty * unit_price
        trx_total += subtotal
        trx_qty   += qty

        transaction_details.append({
            "detail_id"     : f"DTL{detail_counter:08d}",
            "transaction_id": f"TRX{trx_idx+1:08d}",
            "product_id"    : prod["product_id"],   # FK → product
            "product_name"  : prod["product_name"],
            "category"      : prod["category"],
            "quantity"      : qty,
            "unit_price"    : unit_price,
            "discount_pct"  : round(disc * 100, 1),
            "subtotal"      : subtotal,
        })
        detail_counter += 1

    transactions.append({
        "transaction_id"  : f"TRX{trx_idx+1:08d}",
        "tenant_id"       : tenant_id,             # FK → tenant
        "member_id"       : member_id,             # FK → member
        "transaction_date": trx_date.strftime("%Y-%m-%d %H:%M:%S"),
        "total_amount"    : trx_total,
        "total_qty"       : trx_qty,
        "payment_method"  : random.choice(PAYMENT_METHODS),
        "channel"         : random.choice(CHANNELS),
        "status"          : random.choices(
                                ["completed","cancelled","returned"],
                                weights=[85, 10, 5]
                            )[0],
        "discount_amount" : int(trx_total * disc / (1 - disc)) if disc > 0 else 0,
        "delivery_days"   : random.randint(1, 7) if random.random() > 0.3 else None,
        "is_weekend"      : trx_date.weekday() >= 5,
    })

    # Flush ke disk setiap CHUNK_SIZE untuk efisiensi RAM
    if (trx_idx + 1) % CHUNK_SIZE == 0:
        pct  = (trx_idx + 1) / NUM_TRANSACTIONS * 100
        mode = "w" if trx_idx + 1 == CHUNK_SIZE else "a"
        hdr  = (mode == "w")
        pd.DataFrame(transactions).to_csv(
            f"{OUTPUT_DIR}/transaction.csv", mode=mode, header=hdr, index=False)
        pd.DataFrame(transaction_details).to_csv(
            f"{OUTPUT_DIR}/transaction_detail.csv", mode=mode, header=hdr, index=False)
        transactions.clear()
        transaction_details.clear()
        print(f"   ... {trx_idx+1:>9,} / {NUM_TRANSACTIONS:,}  ({pct:.0f}%)"
              f"  |  detail#{detail_counter-1:,}")

# Flush sisa yang belum masuk chunk terakhir
if transactions:
    pd.DataFrame(transactions).to_csv(
        f"{OUTPUT_DIR}/transaction.csv", mode="a", header=False, index=False)
    pd.DataFrame(transaction_details).to_csv(
        f"{OUTPUT_DIR}/transaction_detail.csv", mode="a", header=False, index=False)

# ════════════════════════════════════════════════════════════════════════════
# SUMMARY
# ════════════════════════════════════════════════════════════════════════════
df_trx = pd.read_csv(f"{OUTPUT_DIR}/transaction.csv")
df_dtl = pd.read_csv(f"{OUTPUT_DIR}/transaction_detail.csv")

print("\n" + "="*60)
print("  📊 DATASET SUMMARY")
print("="*60)
print(f"  {'Tabel':<25} {'Jumlah Baris':>12}")
print(f"  {'-'*38}")
print(f"  {'tenant':<25} {len(df_tenants):>12,}")
print(f"  {'member':<25} {len(df_members):>12,}")
print(f"  {'product':<25} {len(df_products):>12,}")
print(f"  {'transaction':<25} {len(df_trx):>12,}")
print(f"  {'transaction_detail':<25} {len(df_dtl):>12,}")
print(f"\n  Rentang tanggal      : {DATE_START.date()} → {DATE_END.date()}")
print(f"  Avg transaksi        : Rp {df_trx['total_amount'].mean():>15,.0f}")
print(f"  Total GMV            : Rp {df_trx['total_amount'].sum():>15,.0f}")
print(f"\n  Diagram Relasi:")
print(f"    tenant ──< member ──< transaction ──< transaction_detail")
print(f"                                 product >──────────────────┘")
print(f"\n  File tersimpan di: {OUTPUT_DIR}/")
print("="*60)
print("  ✅ TAHAP 1 selesai! Lanjut ke 02_setup_databases.py\n")
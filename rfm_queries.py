"""
TAHAP 3 - 16 RFM Queries (Q1 → Q16)
=====================================
Paper: Comparative Evaluation of Serverless Cloud Databases for
       RFM-Based Customer Segmentation: A Case Study on Jakarta's
       Retail Data using Neon and BigQuery

Schema (5 tabel hasil 01_generate_dataset.py):
  tenant             → master merchant/penyewa platform
  member             → pelanggan per tenant          [FK → tenant]
  product            → master produk & kategori
  transaction        → header transaksi              [FK → tenant, member]
  transaction_detail → baris item per transaksi      [FK → transaction, product]

Kompleksitas:
  Level 1 (Q1–Q4)   : Single-table aggregation dasar (1 tabel)
  Level 2 (Q5–Q8)   : Multi-table JOIN + GROUP BY (2–4 tabel)
  Level 3 (Q9–Q12)  : Window functions + subqueries/CTE 1 level
  Level 4 (Q13–Q16) : CTE bertingkat + full RFM scoring + segmentasi

Kompatibel dengan:
  - Neon (PostgreSQL syntax)
  - BigQuery (syntax differences dihandle per query)
"""

# Tanggal referensi untuk Recency (sehari setelah akhir dataset)
REFERENCE_DATE = "2024-07-01"

# ══════════════════════════════════════════════════════════════════════════════
#  LEVEL 1 — Single-table aggregation (tabel: transaction atau member)
#  Tujuan: mengukur baseline performa tanpa JOIN, aggregasi murni
# ══════════════════════════════════════════════════════════════════════════════

Q1 = {
    "id"         : "Q1",
    "name"       : "Total Revenue per Member (Monetary)",
    "level"      : 1,
    "description": "Hitung total belanja (Monetary RFM) per member dari tabel transaction.",
    "neon"       : """
        SELECT
            member_id,
            COUNT(transaction_id)          AS total_transactions,
            SUM(total_amount)              AS total_monetary,
            AVG(total_amount)              AS avg_order_value,
            MIN(total_amount)              AS min_order,
            MAX(total_amount)              AS max_order
        FROM transaction
        WHERE status = 'completed'
        GROUP BY member_id
        ORDER BY total_monetary DESC
        LIMIT 100;
    """,
    "bigquery"   : """
        SELECT
            member_id,
            COUNT(transaction_id)          AS total_transactions,
            SUM(total_amount)              AS total_monetary,
            AVG(total_amount)              AS avg_order_value,
            MIN(total_amount)              AS min_order,
            MAX(total_amount)              AS max_order
        FROM `{project}.{dataset}.transaction`
        WHERE status = 'completed'
        GROUP BY member_id
        ORDER BY total_monetary DESC
        LIMIT 100;
    """,
}

Q2 = {
    "id"         : "Q2",
    "name"       : "Transaction Frequency per Member",
    "level"      : 1,
    "description": "Hitung frekuensi transaksi (Frequency RFM) dan bulan aktif per member.",
    "neon"       : """
        SELECT
            member_id,
            COUNT(DISTINCT transaction_id)                              AS frequency,
            COUNT(DISTINCT DATE_TRUNC('month', transaction_date))       AS active_months,
            COUNT(DISTINCT DATE_TRUNC('month', transaction_date)) * 1.0
                / NULLIF(COUNT(DISTINCT transaction_id), 0)            AS avg_trx_per_month
        FROM transaction
        WHERE status = 'completed'
        GROUP BY member_id
        HAVING COUNT(DISTINCT transaction_id) >= 1
        ORDER BY frequency DESC
        LIMIT 100;
    """,
    "bigquery"   : """
        SELECT
            member_id,
            COUNT(DISTINCT transaction_id)                                  AS frequency,
            COUNT(DISTINCT DATE_TRUNC(transaction_date, MONTH))             AS active_months,
            COUNT(DISTINCT DATE_TRUNC(transaction_date, MONTH)) * 1.0
                / NULLIF(COUNT(DISTINCT transaction_id), 0)                AS avg_trx_per_month
        FROM `{project}.{dataset}.transaction`
        WHERE status = 'completed'
        GROUP BY member_id
        HAVING COUNT(DISTINCT transaction_id) >= 1
        ORDER BY frequency DESC
        LIMIT 100;
    """,
}

Q3 = {
    "id"         : "Q3",
    "name"       : "Recency per Member (Last Transaction)",
    "level"      : 1,
    "description": "Hitung hari sejak transaksi terakhir (Recency RFM) per member.",
    "neon"       : f"""
        SELECT
            member_id,
            MAX(transaction_date)                                           AS last_transaction_date,
            DATE '{REFERENCE_DATE}' - MAX(transaction_date)::DATE           AS recency_days,
            COUNT(transaction_id)                                           AS total_transactions
        FROM transaction
        WHERE status = 'completed'
        GROUP BY member_id
        ORDER BY recency_days ASC
        LIMIT 100;
    """,
    "bigquery"   : f"""
        SELECT
            member_id,
            MAX(transaction_date)                                               AS last_transaction_date,
            DATE_DIFF(DATE '{REFERENCE_DATE}', DATE(MAX(transaction_date)), DAY) AS recency_days,
            COUNT(transaction_id)                                               AS total_transactions
        FROM `{{project}}.{{dataset}}.transaction`
        WHERE status = 'completed'
        GROUP BY member_id
        ORDER BY recency_days ASC
        LIMIT 100;
    """,
}

Q4 = {
    "id"         : "Q4",
    "name"       : "Revenue Distribution by Payment Method & Channel",
    "level"      : 1,
    "description": "Distribusi revenue berdasarkan metode bayar dan channel penjualan.",
    "neon"       : """
        SELECT
            payment_method,
            channel,
            COUNT(transaction_id)              AS total_transactions,
            COUNT(DISTINCT member_id)          AS unique_members,
            SUM(total_amount)                  AS total_revenue,
            AVG(total_amount)                  AS avg_order_value,
            SUM(discount_amount)               AS total_discount_given
        FROM transaction
        WHERE status = 'completed'
        GROUP BY payment_method, channel
        ORDER BY total_revenue DESC;
    """,
    "bigquery"   : """
        SELECT
            payment_method,
            channel,
            COUNT(transaction_id)              AS total_transactions,
            COUNT(DISTINCT member_id)          AS unique_members,
            SUM(total_amount)                  AS total_revenue,
            AVG(total_amount)                  AS avg_order_value,
            SUM(discount_amount)               AS total_discount_given
        FROM `{project}.{dataset}.transaction`
        WHERE status = 'completed'
        GROUP BY payment_method, channel
        ORDER BY total_revenue DESC;
    """,
}

# ══════════════════════════════════════════════════════════════════════════════
#  LEVEL 2 — Multi-table JOIN + GROUP BY (2–4 tabel)
#  Tujuan: mengukur performa JOIN pada dataset besar
# ══════════════════════════════════════════════════════════════════════════════

Q5 = {
    "id"         : "Q5",
    "name"       : "Revenue per Member Tier (JOIN 2 tabel)",
    "level"      : 2,
    "description": "Revenue & frekuensi per tier member (Bronze/Silver/Gold/Platinum). JOIN transaction + member.",
    "neon"       : """
        SELECT
            m.tier,
            COUNT(DISTINCT t.member_id)        AS unique_members,
            COUNT(t.transaction_id)            AS total_transactions,
            SUM(t.total_amount)                AS total_revenue,
            AVG(t.total_amount)                AS avg_order_value,
            SUM(t.discount_amount)             AS total_discount
        FROM transaction t
        JOIN member m ON t.member_id = m.member_id
        WHERE t.status = 'completed'
        GROUP BY m.tier
        ORDER BY total_revenue DESC;
    """,
    "bigquery"   : """
        SELECT
            m.tier,
            COUNT(DISTINCT t.member_id)        AS unique_members,
            COUNT(t.transaction_id)            AS total_transactions,
            SUM(t.total_amount)                AS total_revenue,
            AVG(t.total_amount)                AS avg_order_value,
            SUM(t.discount_amount)             AS total_discount
        FROM `{project}.{dataset}.transaction` t
        JOIN `{project}.{dataset}.member` m ON t.member_id = m.member_id
        WHERE t.status = 'completed'
        GROUP BY m.tier
        ORDER BY total_revenue DESC;
    """,
}

Q6 = {
    "id"         : "Q6",
    "name"       : "Revenue per City & Channel (JOIN 2 tabel)",
    "level"      : 2,
    "description": "Revenue per wilayah Jakarta dan channel penjualan. JOIN transaction + member.",
    "neon"       : """
        SELECT
            m.city,
            t.channel,
            COUNT(DISTINCT t.member_id)             AS unique_members,
            COUNT(t.transaction_id)                 AS total_transactions,
            SUM(t.total_amount)                     AS total_revenue,
            ROUND(AVG(t.delivery_days)::NUMERIC, 1)  AS avg_delivery_days
        FROM transaction t
        JOIN member m ON t.member_id = m.member_id
        WHERE t.status = 'completed'
        GROUP BY m.city, t.channel
        ORDER BY m.city, total_revenue DESC;
    """,
    "bigquery"   : """
        SELECT
            m.city,
            t.channel,
            COUNT(DISTINCT t.member_id)             AS unique_members,
            COUNT(t.transaction_id)                 AS total_transactions,
            SUM(t.total_amount)                     AS total_revenue,
            ROUND(AVG(t.delivery_days), 1)           AS avg_delivery_days
        FROM `{project}.{dataset}.transaction` t
        JOIN `{project}.{dataset}.member` m ON t.member_id = m.member_id
        WHERE t.status = 'completed'
        GROUP BY m.city, t.channel
        ORDER BY m.city, total_revenue DESC;
    """,
}

Q7 = {
    "id"         : "Q7",
    "name"       : "Revenue per Product Category (JOIN 3 tabel)",
    "level"      : 2,
    "description": "Revenue per kategori produk. JOIN transaction_detail + transaction + product.",
    "neon"       : """
        SELECT
            p.category,
            COUNT(DISTINCT td.transaction_id)      AS total_transactions,
            SUM(td.quantity)                       AS total_units_sold,
            SUM(td.subtotal)                       AS total_revenue,
            AVG(td.unit_price)                     AS avg_unit_price,
            COUNT(DISTINCT p.product_id)           AS distinct_products
        FROM transaction_detail td
        JOIN transaction t ON td.transaction_id = t.transaction_id
        JOIN product p     ON td.product_id     = p.product_id
        WHERE t.status = 'completed'
        GROUP BY p.category
        ORDER BY total_revenue DESC;
    """,
    "bigquery"   : """
        SELECT
            p.category,
            COUNT(DISTINCT td.transaction_id)      AS total_transactions,
            SUM(td.quantity)                       AS total_units_sold,
            SUM(td.subtotal)                       AS total_revenue,
            AVG(td.unit_price)                     AS avg_unit_price,
            COUNT(DISTINCT p.product_id)           AS distinct_products
        FROM `{project}.{dataset}.transaction_detail` td
        JOIN `{project}.{dataset}.transaction` t ON td.transaction_id = t.transaction_id
        JOIN `{project}.{dataset}.product`     p ON td.product_id     = p.product_id
        WHERE t.status = 'completed'
        GROUP BY p.category
        ORDER BY total_revenue DESC;
    """,
}

Q8 = {
    "id"         : "Q8",
    "name"       : "Member Spending per Tenant & City (JOIN 4 tabel)",
    "level"      : 2,
    "description": "Revenue per tenant, dipecah per kota member dan kategori produk. JOIN 4 tabel.",
    "neon"       : """
        SELECT
            tn.tenant_name,
            tn.tenant_type,
            m.city,
            p.category,
            COUNT(DISTINCT t.member_id)        AS unique_members,
            COUNT(DISTINCT t.transaction_id)   AS total_transactions,
            SUM(td.subtotal)                   AS total_revenue,
            AVG(td.unit_price)                 AS avg_unit_price
        FROM transaction_detail td
        JOIN transaction t  ON td.transaction_id = t.transaction_id
        JOIN member m       ON t.member_id       = m.member_id
        JOIN tenant tn      ON t.tenant_id       = tn.tenant_id
        JOIN product p      ON td.product_id     = p.product_id
        WHERE t.status = 'completed'
        GROUP BY tn.tenant_name, tn.tenant_type, m.city, p.category
        ORDER BY total_revenue DESC
        LIMIT 200;
    """,
    "bigquery"   : """
        SELECT
            tn.tenant_name,
            tn.tenant_type,
            m.city,
            p.category,
            COUNT(DISTINCT t.member_id)        AS unique_members,
            COUNT(DISTINCT t.transaction_id)   AS total_transactions,
            SUM(td.subtotal)                   AS total_revenue,
            AVG(td.unit_price)                 AS avg_unit_price
        FROM `{project}.{dataset}.transaction_detail` td
        JOIN `{project}.{dataset}.transaction` t  ON td.transaction_id = t.transaction_id
        JOIN `{project}.{dataset}.member`      m  ON t.member_id       = m.member_id
        JOIN `{project}.{dataset}.tenant`      tn ON t.tenant_id       = tn.tenant_id
        JOIN `{project}.{dataset}.product`     p  ON td.product_id     = p.product_id
        WHERE t.status = 'completed'
        GROUP BY tn.tenant_name, tn.tenant_type, m.city, p.category
        ORDER BY total_revenue DESC
        LIMIT 200;
    """,
}

# ══════════════════════════════════════════════════════════════════════════════
#  LEVEL 3 — Window functions + subqueries / 1-level CTE
#  Tujuan: mengukur performa window function & subquery pada dataset besar
# ══════════════════════════════════════════════════════════════════════════════

Q9 = {
    "id"         : "Q9",
    "name"       : "Member Rank by Revenue per City (RANK Window)",
    "level"      : 3,
    "description": "Ranking member per kota berdasarkan total belanja menggunakan RANK().",
    "neon"       : """
        SELECT
            member_id,
            city,
            total_revenue,
            RANK()         OVER (PARTITION BY city ORDER BY total_revenue DESC) AS city_rank,
            PERCENT_RANK() OVER (ORDER BY total_revenue DESC)                   AS global_pct_rank
        FROM (
            SELECT
                t.member_id,
                m.city,
                SUM(t.total_amount) AS total_revenue
            FROM transaction t
            JOIN member m ON t.member_id = m.member_id
            WHERE t.status = 'completed'
            GROUP BY t.member_id, m.city
        ) sub
        ORDER BY city, city_rank
        LIMIT 300;
    """,
    "bigquery"   : """
        SELECT
            member_id,
            city,
            total_revenue,
            RANK()         OVER (PARTITION BY city ORDER BY total_revenue DESC) AS city_rank,
            PERCENT_RANK() OVER (ORDER BY total_revenue DESC)                   AS global_pct_rank
        FROM (
            SELECT
                t.member_id,
                m.city,
                SUM(t.total_amount) AS total_revenue
            FROM `{project}.{dataset}.transaction` t
            JOIN `{project}.{dataset}.member` m ON t.member_id = m.member_id
            WHERE t.status = 'completed'
            GROUP BY t.member_id, m.city
        ) sub
        ORDER BY city, city_rank
        LIMIT 300;
    """,
}

Q10 = {
    "id"         : "Q10",
    "name"       : "Rolling 3-Month Revenue per Member (SUM Window)",
    "level"      : 3,
    "description": "Revenue rolling 3 bulan per member untuk identifikasi tren belanja.",
    "neon"       : """
        SELECT
            member_id,
            month,
            monthly_revenue,
            SUM(monthly_revenue)
                OVER (PARTITION BY member_id
                      ORDER BY month
                      ROWS BETWEEN 2 PRECEDING AND CURRENT ROW) AS rolling_3m_revenue,
            AVG(monthly_revenue)
                OVER (PARTITION BY member_id
                      ORDER BY month
                      ROWS BETWEEN 2 PRECEDING AND CURRENT ROW) AS rolling_3m_avg
        FROM (
            SELECT
                member_id,
                TO_CHAR(transaction_date, 'YYYY-MM') AS month,
                SUM(total_amount)                    AS monthly_revenue
            FROM transaction
            WHERE status = 'completed'
            GROUP BY member_id, TO_CHAR(transaction_date, 'YYYY-MM')
        ) monthly
        ORDER BY member_id, month
        LIMIT 500;
    """,
    "bigquery"   : """
        SELECT
            member_id,
            month,
            monthly_revenue,
            SUM(monthly_revenue)
                OVER (PARTITION BY member_id
                      ORDER BY month
                      ROWS BETWEEN 2 PRECEDING AND CURRENT ROW) AS rolling_3m_revenue,
            AVG(monthly_revenue)
                OVER (PARTITION BY member_id
                      ORDER BY month
                      ROWS BETWEEN 2 PRECEDING AND CURRENT ROW) AS rolling_3m_avg
        FROM (
            SELECT
                member_id,
                FORMAT_DATE('%Y-%m', DATE(transaction_date)) AS month,
                SUM(total_amount)                            AS monthly_revenue
            FROM `{project}.{dataset}.transaction`
            WHERE status = 'completed'
            GROUP BY member_id, month
        ) monthly
        ORDER BY member_id, month
        LIMIT 500;
    """,
}

Q11 = {
    "id"         : "Q11",
    "name"       : "Top 3 Product per Category (ROW_NUMBER Window)",
    "level"      : 3,
    "description": "Produk terlaris (top 3) per kategori menggunakan ROW_NUMBER().",
    "neon"       : """
        SELECT category, product_name, total_revenue, units_sold, revenue_rank
        FROM (
            SELECT
                p.category,
                p.product_name,
                SUM(td.subtotal)  AS total_revenue,
                SUM(td.quantity)  AS units_sold,
                ROW_NUMBER() OVER (PARTITION BY p.category
                                   ORDER BY SUM(td.subtotal) DESC) AS revenue_rank
            FROM transaction_detail td
            JOIN transaction t ON td.transaction_id = t.transaction_id
            JOIN product p     ON td.product_id     = p.product_id
            WHERE t.status = 'completed'
            GROUP BY p.category, p.product_name
        ) ranked
        WHERE revenue_rank <= 3
        ORDER BY category, revenue_rank;
    """,
    "bigquery"   : """
        SELECT category, product_name, total_revenue, units_sold, revenue_rank
        FROM (
            SELECT
                p.category,
                p.product_name,
                SUM(td.subtotal)  AS total_revenue,
                SUM(td.quantity)  AS units_sold,
                ROW_NUMBER() OVER (PARTITION BY p.category
                                   ORDER BY SUM(td.subtotal) DESC) AS revenue_rank
            FROM `{project}.{dataset}.transaction_detail` td
            JOIN `{project}.{dataset}.transaction` t ON td.transaction_id = t.transaction_id
            JOIN `{project}.{dataset}.product`     p ON td.product_id     = p.product_id
            WHERE t.status = 'completed'
            GROUP BY p.category, p.product_name
        ) ranked
        WHERE revenue_rank <= 3
        ORDER BY category, revenue_rank;
    """,
}

Q12 = {
    "id"         : "Q12",
    "name"       : "Member CLV with Cohort & Purchase Interval",
    "level"      : 3,
    "description": "Customer Lifetime Value per cohort join_date + rata-rata interval pembelian.",
    "neon"       : f"""
        SELECT
            cohort_month,
            COUNT(DISTINCT member_id)             AS cohort_size,
            AVG(total_transactions)               AS avg_frequency,
            ROUND(AVG(total_revenue)::NUMERIC, 0) AS avg_clv,
            ROUND(AVG(avg_days_between_orders)::NUMERIC, 1) AS avg_purchase_interval_days
        FROM (
            SELECT
                t.member_id,
                TO_CHAR(m.join_date, 'YYYY-MM')   AS cohort_month,
                COUNT(t.transaction_id)            AS total_transactions,
                SUM(t.total_amount)                AS total_revenue,
                CASE WHEN COUNT(t.transaction_id) > 1
                     THEN (DATE '{REFERENCE_DATE}' - MIN(t.transaction_date)::DATE)::FLOAT
                          / NULLIF(COUNT(t.transaction_id) - 1, 0)
                     ELSE NULL END                 AS avg_days_between_orders
            FROM transaction t
            JOIN member m ON t.member_id = m.member_id
            WHERE t.status = 'completed'
            GROUP BY t.member_id, m.join_date
        ) cust_stats
        GROUP BY cohort_month
        ORDER BY cohort_month;
    """,
    "bigquery"   : f"""
        SELECT
            cohort_month,
            COUNT(DISTINCT member_id)             AS cohort_size,
            AVG(total_transactions)               AS avg_frequency,
            ROUND(AVG(total_revenue), 0)          AS avg_clv,
            ROUND(AVG(avg_days_between_orders), 1) AS avg_purchase_interval_days
        FROM (
            SELECT
                t.member_id,
                FORMAT_DATE('%Y-%m', m.join_date)  AS cohort_month,
                COUNT(t.transaction_id)            AS total_transactions,
                SUM(t.total_amount)                AS total_revenue,
                CASE WHEN COUNT(t.transaction_id) > 1
                     THEN DATE_DIFF(DATE '{REFERENCE_DATE}', DATE(MIN(t.transaction_date)), DAY)
                          / NULLIF(COUNT(t.transaction_id) - 1, 0)
                     ELSE NULL END                 AS avg_days_between_orders
            FROM `{{project}}.{{dataset}}.transaction` t
            JOIN `{{project}}.{{dataset}}.member` m ON t.member_id = m.member_id
            WHERE t.status = 'completed'
            GROUP BY t.member_id, m.join_date
        ) cust_stats
        GROUP BY cohort_month
        ORDER BY cohort_month;
    """,
}

# ══════════════════════════════════════════════════════════════════════════════
#  LEVEL 4 — CTE bertingkat + Full RFM Scoring + Segmentation
#  Tujuan: query paling berat, mengukur kemampuan DB untuk pipeline analitik penuh
# ══════════════════════════════════════════════════════════════════════════════

Q13 = {
    "id"         : "Q13",
    "name"       : "Full RFM Score Calculation (2-CTE)",
    "level"      : 4,
    "description": "Hitung R, F, M score (1–5) untuk semua member menggunakan NTILE. 2 CTE.",
    "neon"       : f"""
        WITH rfm_base AS (
            SELECT
                member_id,
                DATE '{REFERENCE_DATE}' - MAX(transaction_date)::DATE AS recency_days,
                COUNT(transaction_id)                                  AS frequency,
                SUM(total_amount)                                      AS monetary
            FROM transaction
            WHERE status = 'completed'
            GROUP BY member_id
        ),
        rfm_scores AS (
            SELECT
                member_id,
                recency_days,
                frequency,
                monetary,
                NTILE(5) OVER (ORDER BY recency_days DESC) AS r_score,
                NTILE(5) OVER (ORDER BY frequency   ASC)  AS f_score,
                NTILE(5) OVER (ORDER BY monetary    ASC)  AS m_score
            FROM rfm_base
        )
        SELECT
            member_id,
            recency_days,
            frequency,
            monetary,
            r_score,
            f_score,
            m_score,
            (r_score + f_score + m_score)                          AS rfm_total,
            CONCAT(r_score::TEXT, f_score::TEXT, m_score::TEXT)    AS rfm_cell
        FROM rfm_scores
        ORDER BY rfm_total DESC
        LIMIT 500;
    """,
    "bigquery"   : f"""
        WITH rfm_base AS (
            SELECT
                member_id,
                DATE_DIFF(DATE '{REFERENCE_DATE}', DATE(MAX(transaction_date)), DAY) AS recency_days,
                COUNT(transaction_id)                                                  AS frequency,
                SUM(total_amount)                                                      AS monetary
            FROM `{{project}}.{{dataset}}.transaction`
            WHERE status = 'completed'
            GROUP BY member_id
        ),
        rfm_scores AS (
            SELECT
                member_id,
                recency_days,
                frequency,
                monetary,
                NTILE(5) OVER (ORDER BY recency_days DESC) AS r_score,
                NTILE(5) OVER (ORDER BY frequency   ASC)  AS f_score,
                NTILE(5) OVER (ORDER BY monetary    ASC)  AS m_score
            FROM rfm_base
        )
        SELECT
            member_id,
            recency_days,
            frequency,
            monetary,
            r_score,
            f_score,
            m_score,
            (r_score + f_score + m_score)                                              AS rfm_total,
            CONCAT(CAST(r_score AS STRING), CAST(f_score AS STRING), CAST(m_score AS STRING)) AS rfm_cell
        FROM rfm_scores
        ORDER BY rfm_total DESC
        LIMIT 500;
    """,
}

Q14 = {
    "id"         : "Q14",
    "name"       : "RFM Customer Segmentation (3-CTE)",
    "level"      : 4,
    "description": "Klasifikasi member ke 8 segmen RFM (Champions, Loyal, dll). 3 CTE bertingkat.",
    "neon"       : f"""
        WITH rfm_base AS (
            SELECT
                member_id,
                DATE '{REFERENCE_DATE}' - MAX(transaction_date)::DATE AS recency_days,
                COUNT(transaction_id)                                  AS frequency,
                SUM(total_amount)                                      AS monetary
            FROM transaction
            WHERE status = 'completed'
            GROUP BY member_id
        ),
        rfm_scores AS (
            SELECT *,
                NTILE(5) OVER (ORDER BY recency_days DESC) AS r_score,
                NTILE(5) OVER (ORDER BY frequency   ASC)  AS f_score,
                NTILE(5) OVER (ORDER BY monetary    ASC)  AS m_score
            FROM rfm_base
        ),
        rfm_segments AS (
            SELECT *,
                CASE
                    WHEN r_score >= 4 AND f_score >= 4 AND m_score >= 4 THEN 'Champions'
                    WHEN r_score >= 3 AND f_score >= 3                  THEN 'Loyal Customers'
                    WHEN r_score >= 4 AND f_score <= 2                  THEN 'Promising'
                    WHEN r_score >= 3 AND f_score <= 2 AND m_score >= 3 THEN 'Potential Loyalists'
                    WHEN r_score <= 2 AND f_score >= 4 AND m_score >= 4 THEN 'At Risk'
                    WHEN r_score <= 2 AND f_score >= 3                  THEN 'Cant Lose Them'
                    WHEN r_score <= 2 AND f_score <= 2 AND m_score <= 2 THEN 'Lost'
                    ELSE 'Need Attention'
                END AS segment
            FROM rfm_scores
        )
        SELECT
            segment,
            COUNT(*)                                     AS member_count,
            ROUND(AVG(recency_days)::NUMERIC, 1)         AS avg_recency_days,
            ROUND(AVG(frequency)::NUMERIC, 1)            AS avg_frequency,
            ROUND(AVG(monetary)::NUMERIC, 0)             AS avg_monetary
        FROM rfm_segments
        GROUP BY segment
        ORDER BY avg_monetary DESC;
    """,
    "bigquery"   : f"""
        WITH rfm_base AS (
            SELECT
                member_id,
                DATE_DIFF(DATE '{REFERENCE_DATE}', DATE(MAX(transaction_date)), DAY) AS recency_days,
                COUNT(transaction_id)                                                  AS frequency,
                SUM(total_amount)                                                      AS monetary
            FROM `{{project}}.{{dataset}}.transaction`
            WHERE status = 'completed'
            GROUP BY member_id
        ),
        rfm_scores AS (
            SELECT *,
                NTILE(5) OVER (ORDER BY recency_days DESC) AS r_score,
                NTILE(5) OVER (ORDER BY frequency   ASC)  AS f_score,
                NTILE(5) OVER (ORDER BY monetary    ASC)  AS m_score
            FROM rfm_base
        ),
        rfm_segments AS (
            SELECT *,
                CASE
                    WHEN r_score >= 4 AND f_score >= 4 AND m_score >= 4 THEN 'Champions'
                    WHEN r_score >= 3 AND f_score >= 3                  THEN 'Loyal Customers'
                    WHEN r_score >= 4 AND f_score <= 2                  THEN 'Promising'
                    WHEN r_score >= 3 AND f_score <= 2 AND m_score >= 3 THEN 'Potential Loyalists'
                    WHEN r_score <= 2 AND f_score >= 4 AND m_score >= 4 THEN 'At Risk'
                    WHEN r_score <= 2 AND f_score >= 3                  THEN 'Cant Lose Them'
                    WHEN r_score <= 2 AND f_score <= 2 AND m_score <= 2 THEN 'Lost'
                    ELSE 'Need Attention'
                END AS segment
            FROM rfm_scores
        )
        SELECT
            segment,
            COUNT(*)                    AS member_count,
            ROUND(AVG(recency_days), 1) AS avg_recency_days,
            ROUND(AVG(frequency), 1)    AS avg_frequency,
            ROUND(AVG(monetary), 0)     AS avg_monetary
        FROM rfm_segments
        GROUP BY segment
        ORDER BY avg_monetary DESC;
    """,
}

Q15 = {
    "id"         : "Q15",
    "name"       : "RFM Segment × City × Tier Distribution (4-CTE)",
    "level"      : 4,
    "description": "Cross-tab RFM segment × kota Jakarta × tier member. 4 CTE bertingkat.",
    "neon"       : f"""
        WITH rfm_base AS (
            SELECT
                t.member_id,
                m.city,
                m.tier,
                m.gender,
                DATE '{REFERENCE_DATE}' - MAX(t.transaction_date)::DATE AS recency_days,
                COUNT(t.transaction_id)                                  AS frequency,
                SUM(t.total_amount)                                      AS monetary
            FROM transaction t
            JOIN member m ON t.member_id = m.member_id
            WHERE t.status = 'completed'
            GROUP BY t.member_id, m.city, m.tier, m.gender
        ),
        rfm_scores AS (
            SELECT *,
                NTILE(5) OVER (ORDER BY recency_days DESC) AS r_score,
                NTILE(5) OVER (ORDER BY frequency   ASC)  AS f_score,
                NTILE(5) OVER (ORDER BY monetary    ASC)  AS m_score
            FROM rfm_base
        ),
        rfm_labeled AS (
            SELECT *,
                CASE
                    WHEN r_score >= 4 AND f_score >= 4 AND m_score >= 4 THEN 'Champions'
                    WHEN r_score >= 3 AND f_score >= 3                  THEN 'Loyal Customers'
                    WHEN r_score >= 4 AND f_score <= 2                  THEN 'Promising'
                    WHEN r_score <= 2 AND f_score >= 4 AND m_score >= 4 THEN 'At Risk'
                    WHEN r_score <= 2 AND f_score <= 2 AND m_score <= 2 THEN 'Lost'
                    ELSE 'Need Attention'
                END AS segment,
                (r_score + f_score + m_score) AS rfm_total
            FROM rfm_scores
        ),
        summary AS (
            SELECT
                city,
                tier,
                segment,
                COUNT(*)                                     AS member_count,
                ROUND(AVG(monetary)::NUMERIC, 0)             AS avg_monetary,
                ROUND(AVG(frequency)::NUMERIC, 1)            AS avg_frequency,
                ROUND(AVG(recency_days)::NUMERIC, 1)         AS avg_recency_days,
                COUNT(*) FILTER (WHERE gender = 'F')         AS female_count
            FROM rfm_labeled
            GROUP BY city, tier, segment
        )
        SELECT *,
            ROUND(female_count * 100.0 / NULLIF(member_count, 0), 1) AS female_pct
        FROM summary
        ORDER BY city, tier, member_count DESC;
    """,
    "bigquery"   : f"""
        WITH rfm_base AS (
            SELECT
                t.member_id,
                m.city,
                m.tier,
                m.gender,
                DATE_DIFF(DATE '{REFERENCE_DATE}', DATE(MAX(t.transaction_date)), DAY) AS recency_days,
                COUNT(t.transaction_id)                                                  AS frequency,
                SUM(t.total_amount)                                                      AS monetary
            FROM `{{project}}.{{dataset}}.transaction` t
            JOIN `{{project}}.{{dataset}}.member` m ON t.member_id = m.member_id
            WHERE t.status = 'completed'
            GROUP BY t.member_id, m.city, m.tier, m.gender
        ),
        rfm_scores AS (
            SELECT *,
                NTILE(5) OVER (ORDER BY recency_days DESC) AS r_score,
                NTILE(5) OVER (ORDER BY frequency   ASC)  AS f_score,
                NTILE(5) OVER (ORDER BY monetary    ASC)  AS m_score
            FROM rfm_base
        ),
        rfm_labeled AS (
            SELECT *,
                CASE
                    WHEN r_score >= 4 AND f_score >= 4 AND m_score >= 4 THEN 'Champions'
                    WHEN r_score >= 3 AND f_score >= 3                  THEN 'Loyal Customers'
                    WHEN r_score >= 4 AND f_score <= 2                  THEN 'Promising'
                    WHEN r_score <= 2 AND f_score >= 4 AND m_score >= 4 THEN 'At Risk'
                    WHEN r_score <= 2 AND f_score <= 2 AND m_score <= 2 THEN 'Lost'
                    ELSE 'Need Attention'
                END AS segment,
                (r_score + f_score + m_score) AS rfm_total
            FROM rfm_scores
        ),
        summary AS (
            SELECT
                city,
                tier,
                segment,
                COUNT(*)                AS member_count,
                ROUND(AVG(monetary), 0) AS avg_monetary,
                ROUND(AVG(frequency), 1) AS avg_frequency,
                ROUND(AVG(recency_days), 1) AS avg_recency_days,
                COUNTIF(gender = 'F')   AS female_count
            FROM rfm_labeled
            GROUP BY city, tier, segment
        )
        SELECT *,
            ROUND(female_count * 100.0 / NULLIF(member_count, 0), 1) AS female_pct
        FROM summary
        ORDER BY city, tier, member_count DESC;
    """,
}

Q16 = {
    "id"         : "Q16",
    "name"       : "Full RFM Pipeline + Category Affinity + Tenant Profile (5-CTE)",
    "level"      : 4,
    "description": """Query paling kompleks: Full RFM scoring + category affinity (produk favorit per member)
    + profil member + segmentasi + ringkasan per segment-kota-kategori. 5 CTE bertingkat.
    Ini adalah query benchmark utama untuk evaluasi performa analitik end-to-end.""",
    "neon"       : f"""
        WITH rfm_base AS (
            SELECT
                t.member_id,
                DATE '{REFERENCE_DATE}' - MAX(t.transaction_date)::DATE AS recency_days,
                COUNT(DISTINCT t.transaction_id)                         AS frequency,
                SUM(t.total_amount)                                      AS monetary,
                AVG(t.total_amount)                                      AS avg_order_value,
                SUM(CASE WHEN t.is_weekend THEN t.total_amount ELSE 0 END) AS weekend_spend,
                MODE() WITHIN GROUP (ORDER BY t.payment_method)          AS fav_payment,
                MODE() WITHIN GROUP (ORDER BY t.channel)                 AS fav_channel
            FROM transaction t
            WHERE t.status = 'completed'
            GROUP BY t.member_id
        ),
        category_affinity AS (
            SELECT
                t.member_id,
                p.category,
                SUM(td.subtotal)  AS cat_spend,
                ROW_NUMBER() OVER (PARTITION BY t.member_id
                                   ORDER BY SUM(td.subtotal) DESC) AS cat_rank
            FROM transaction_detail td
            JOIN transaction t ON td.transaction_id = t.transaction_id
            JOIN product p     ON td.product_id     = p.product_id
            WHERE t.status = 'completed'
            GROUP BY t.member_id, p.category
        ),
        top_category AS (
            SELECT member_id, category AS top_category
            FROM category_affinity
            WHERE cat_rank = 1
        ),
        rfm_scores AS (
            SELECT
                r.*,
                NTILE(5) OVER (ORDER BY r.recency_days DESC) AS r_score,
                NTILE(5) OVER (ORDER BY r.frequency   ASC)  AS f_score,
                NTILE(5) OVER (ORDER BY r.monetary    ASC)  AS m_score
            FROM rfm_base r
        ),
        rfm_final AS (
            SELECT
                rs.*,
                tc.top_category,
                m.city,
                m.district,
                m.tier,
                m.age,
                m.gender,
                m.is_active,
                CASE
                    WHEN rs.r_score >= 4 AND rs.f_score >= 4 AND rs.m_score >= 4 THEN 'Champions'
                    WHEN rs.r_score >= 3 AND rs.f_score >= 3                     THEN 'Loyal Customers'
                    WHEN rs.r_score >= 4 AND rs.f_score <= 2                     THEN 'Promising'
                    WHEN rs.r_score >= 3 AND rs.f_score <= 2 AND rs.m_score >= 3 THEN 'Potential Loyalists'
                    WHEN rs.r_score <= 2 AND rs.f_score >= 4 AND rs.m_score >= 4 THEN 'At Risk'
                    WHEN rs.r_score <= 2 AND rs.f_score >= 3                     THEN 'Cant Lose Them'
                    WHEN rs.r_score <= 2 AND rs.f_score <= 2 AND rs.m_score <= 2 THEN 'Lost'
                    ELSE 'Need Attention'
                END AS segment,
                (rs.r_score + rs.f_score + rs.m_score)                     AS rfm_total,
                CONCAT(rs.r_score::TEXT, rs.f_score::TEXT, rs.m_score::TEXT) AS rfm_cell
            FROM rfm_scores rs
            JOIN top_category tc ON rs.member_id = tc.member_id
            JOIN member m        ON rs.member_id = m.member_id
        )
        SELECT
            segment,
            city,
            top_category,
            COUNT(*)                                            AS member_count,
            ROUND(AVG(recency_days)::NUMERIC, 1)               AS avg_recency_days,
            ROUND(AVG(frequency)::NUMERIC, 1)                  AS avg_frequency,
            ROUND(AVG(monetary)::NUMERIC, 0)                   AS avg_monetary,
            ROUND(AVG(avg_order_value)::NUMERIC, 0)            AS avg_order_value,
            ROUND(AVG(weekend_spend)::NUMERIC, 0)              AS avg_weekend_spend,
            ROUND(AVG(age)::NUMERIC, 1)                        AS avg_age,
            COUNT(*) FILTER (WHERE gender = 'F')               AS female_count,
            COUNT(*) FILTER (WHERE is_active = TRUE)           AS active_member_count,
            ROUND(
                COUNT(*) FILTER (WHERE is_active = TRUE) * 100.0
                / NULLIF(COUNT(*), 0), 1
            )                                                  AS active_member_pct
        FROM rfm_final
        GROUP BY segment, city, top_category
        ORDER BY segment, city, member_count DESC;
    """,
    "bigquery"   : f"""
        WITH rfm_base AS (
            SELECT
                t.member_id,
                DATE_DIFF(DATE '{REFERENCE_DATE}', DATE(MAX(t.transaction_date)), DAY) AS recency_days,
                COUNT(DISTINCT t.transaction_id)                                         AS frequency,
                SUM(t.total_amount)                                                      AS monetary,
                AVG(t.total_amount)                                                      AS avg_order_value,
                SUM(CASE WHEN t.is_weekend THEN t.total_amount ELSE 0 END)               AS weekend_spend,
                APPROX_TOP_COUNT(t.payment_method, 1)[OFFSET(0)].value                  AS fav_payment,
                APPROX_TOP_COUNT(t.channel, 1)[OFFSET(0)].value                         AS fav_channel
            FROM `{{project}}.{{dataset}}.transaction` t
            WHERE t.status = 'completed'
            GROUP BY t.member_id
        ),
        category_affinity AS (
            SELECT
                t.member_id,
                p.category,
                SUM(td.subtotal) AS cat_spend,
                ROW_NUMBER() OVER (PARTITION BY t.member_id
                                   ORDER BY SUM(td.subtotal) DESC) AS cat_rank
            FROM `{{project}}.{{dataset}}.transaction_detail` td
            JOIN `{{project}}.{{dataset}}.transaction` t ON td.transaction_id = t.transaction_id
            JOIN `{{project}}.{{dataset}}.product`     p ON td.product_id     = p.product_id
            WHERE t.status = 'completed'
            GROUP BY t.member_id, p.category
        ),
        top_category AS (
            SELECT member_id, category AS top_category
            FROM category_affinity
            WHERE cat_rank = 1
        ),
        rfm_scores AS (
            SELECT
                r.*,
                NTILE(5) OVER (ORDER BY r.recency_days DESC) AS r_score,
                NTILE(5) OVER (ORDER BY r.frequency   ASC)  AS f_score,
                NTILE(5) OVER (ORDER BY r.monetary    ASC)  AS m_score
            FROM rfm_base r
        ),
        rfm_final AS (
            SELECT
                rs.*,
                tc.top_category,
                m.city,
                m.district,
                m.tier,
                m.age,
                m.gender,
                m.is_active,
                CASE
                    WHEN rs.r_score >= 4 AND rs.f_score >= 4 AND rs.m_score >= 4 THEN 'Champions'
                    WHEN rs.r_score >= 3 AND rs.f_score >= 3                     THEN 'Loyal Customers'
                    WHEN rs.r_score >= 4 AND rs.f_score <= 2                     THEN 'Promising'
                    WHEN rs.r_score >= 3 AND rs.f_score <= 2 AND rs.m_score >= 3 THEN 'Potential Loyalists'
                    WHEN rs.r_score <= 2 AND rs.f_score >= 4 AND rs.m_score >= 4 THEN 'At Risk'
                    WHEN rs.r_score <= 2 AND rs.f_score >= 3                     THEN 'Cant Lose Them'
                    WHEN rs.r_score <= 2 AND rs.f_score <= 2 AND rs.m_score <= 2 THEN 'Lost'
                    ELSE 'Need Attention'
                END AS segment,
                (rs.r_score + rs.f_score + rs.m_score)                                          AS rfm_total,
                CONCAT(CAST(rs.r_score AS STRING), CAST(rs.f_score AS STRING), CAST(rs.m_score AS STRING)) AS rfm_cell
            FROM rfm_scores rs
            JOIN top_category tc ON rs.member_id = tc.member_id
            JOIN `{{project}}.{{dataset}}.member` m ON rs.member_id = m.member_id
        )
        SELECT
            segment,
            city,
            top_category,
            COUNT(*)                                 AS member_count,
            ROUND(AVG(recency_days), 1)              AS avg_recency_days,
            ROUND(AVG(frequency), 1)                 AS avg_frequency,
            ROUND(AVG(monetary), 0)                  AS avg_monetary,
            ROUND(AVG(avg_order_value), 0)           AS avg_order_value,
            ROUND(AVG(weekend_spend), 0)             AS avg_weekend_spend,
            ROUND(AVG(age), 1)                       AS avg_age,
            COUNTIF(gender = 'F')                    AS female_count,
            COUNTIF(is_active = TRUE)                AS active_member_count,
            ROUND(COUNTIF(is_active = TRUE) * 100.0
                  / NULLIF(COUNT(*), 0), 1)          AS active_member_pct
        FROM rfm_final
        GROUP BY segment, city, top_category
        ORDER BY segment, city, member_count DESC;
    """,
}

# ── Registry semua query ──────────────────────────────────────────────────────
ALL_QUERIES = [Q1, Q2, Q3, Q4, Q5, Q6, Q7, Q8,
               Q9, Q10, Q11, Q12, Q13, Q14, Q15, Q16]

if __name__ == "__main__":
    print("=" * 80)
    print("  📋 RFM Query Registry — Neon vs BigQuery Benchmark")
    print(f"  Schema: tenant / member / product / transaction / transaction_detail")
    print("=" * 80)
    print(f"\n{'ID':<5} {'Level':<8} {'# Tabel':<9} {'Name':<48} {'Neon Lines'}")
    print("-" * 80)

    TABLE_COUNT = {
        "Q1": 1, "Q2": 1, "Q3": 1, "Q4": 1,
        "Q5": 2, "Q6": 2, "Q7": 3, "Q8": 5,
        "Q9": 2, "Q10": 1, "Q11": 3, "Q12": 2,
        "Q13": 1, "Q14": 1, "Q15": 2, "Q16": 4,
    }

    for q in ALL_QUERIES:
        neon_lines = len([l for l in q["neon"].strip().split("\n") if l.strip()])
        n_tbl      = TABLE_COUNT.get(q["id"], "?")
        print(f"{q['id']:<5} L{q['level']:<7} {n_tbl:<9} {q['name']:<48} {neon_lines}")

    print(f"\n  Total: {len(ALL_QUERIES)} queries | 4 complexity levels | 5 tabel schema")
    print("=" * 80)
    print("\n  Distribusi Kompleksitas:")
    for lvl, label in [(1,"Single-table aggregation"),(2,"Multi-table JOIN"),(3,"Window + subquery"),(4,"Full RFM CTE")]:
        qs = [q["id"] for q in ALL_QUERIES if q["level"] == lvl]
        print(f"    L{lvl} ({label}): {', '.join(qs)}")
    print("\n  ✅ Semua query siap. Lanjut ke 04_benchmark_engine.py\n")
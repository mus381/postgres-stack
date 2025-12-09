import requests
import psycopg2
import time
from datetime import datetime, timedelta, timezone

# -------------------- CONFIG --------------------

DB_CONFIG = {
    "host": "localhost",
    "database": "postgres",
    "user": "postgres",
    "password": "postgres"
}

API_URL = "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin&vs_currencies=usd"
MAX_RETRIES = 5

# -------------------- HELPERS --------------------

def log(msg):
    ts = datetime.now(timezone.utc).isoformat()
    print(f"[{ts}] {msg}")

# -------------------- INGEST --------------------

def fetch_price():
    attempt = 0

    while attempt < MAX_RETRIES:
        try:
            r = requests.get(API_URL, timeout=10)
            data = r.json()
            price = float(data["bitcoin"]["usd"])

            if price <= 0:
                raise ValueError("Invalid price")

            return price

        except Exception as e:
            attempt += 1
            wait = 2 ** attempt
            log(f"API failed ({e}) - retrying in {wait}s")
            time.sleep(wait)

    raise RuntimeError("API failed after multiple retries")

# -------------------- PERSIST --------------------

def save_price(price):
    conn = None
    cur = None

    try:
        conn = psycopg2.connect(**DB_CONFIG)
        cur = conn.cursor()

        # Ensure table exists
        cur.execute("""
            CREATE TABLE IF NOT EXISTS btc_price (
                ts TIMESTAMP PRIMARY KEY,
                price NUMERIC NOT NULL
            )
        """)

        ts = datetime.now(timezone.utc)

        # Insert (idempotent)
        cur.execute("""
            INSERT INTO btc_price (ts, price)
            VALUES (%s, %s)
            ON CONFLICT DO NOTHING
        """, (ts, price))

        # Compare with ~24h ago
        cur.execute("""
            SELECT price FROM btc_price
            WHERE ts <= %s
            ORDER BY ts DESC
            LIMIT 1
        """, (ts - timedelta(hours=24),))

        old = cur.fetchone()

        if old:
            old_price = float(old[0])
            pct_change = ((price - old_price) / old_price) * 100
            log(f"24h change: {pct_change:.2f}%")

            if pct_change <= -5:
                log("ALERT: BTC dropped more than 5% in 24h!")

        conn.commit()

    except Exception as e:
        log(f"DB failure: {e}")

    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

# -------------------- MAIN --------------------

def main():
    log("Pipeline started")

    try:
        price = fetch_price()
        save_price(price)
        log(f"Saved price: {price}")

    except Exception as e:
        log(f"Hard failure: {e}")

# -------------------- BOOT --------------------

if __name__ == "__main__":
    main()

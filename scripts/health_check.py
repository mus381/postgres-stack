#!/usr/bin/env python3
from datetime import datetime, timezone, timedelta
import psycopg2

DB_CONFIG = {
    "host": "localhost",
    "database": "postgres",
    "user": "postgres",
    "password": "postgres"
}

def main():
    conn = psycopg2.connect(**DB_CONFIG)
    cur = conn.cursor()

    cur.execute("""
        SELECT MAX(ts) FROM btc_price
    """)

    row = cur.fetchone()
    last = row[0]

    if last is None:
        print("❌ NO DATA FOUND")
        return

    # Force DB timestamp into UTC-aware
    last = last.replace(tzinfo=timezone.utc)

    now = datetime.now(timezone.utc)

    if now - last > timedelta(minutes=10):
        print("❌ PIPELINE STALE")
    else:
        print("✅ PIPELINE HEALTHY")

    cur.close()
    conn.close()

if __name__ == "__main__":
    main()

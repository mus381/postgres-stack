#!/usr/bin/env python3
"""
scripts/monitor.py
Checks:
 - last insert timestamp in btc_price
 - row count in last 24 hours
 - error count from logs/pipeline.log in last 24h
 - current BTC price from CoinGecko
Writes alerts to logs/alerts.log with timestamp + severity.
Prints short dashboard line for console.
"""

from datetime import datetime, timedelta, timezone
import psycopg2
import requests
import os
import sys

# CONFIG - update if your env differs
DB_CONFIG = {
    "host": os.getenv("POSTGRES_HOST", "localhost"),
    "database": os.getenv("POSTGRES_DB", "postgres"),
    "user": os.getenv("POSTGRES_USER", "postgres"),
    "password": os.getenv("POSTGRES_PASSWORD", "postgres"),
}
PIPELINE_LOG = os.getenv("PIPELINE_LOG", os.path.join(os.path.dirname(__file__), "..", "logs", "pipeline.log"))
ALERT_LOG = os.getenv("ALERT_LOG", os.path.join(os.path.dirname(__file__), "..", "logs", "alerts.log"))
COINGECKO_API = "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin&vs_currencies=usd"

# Thresholds
FRESHNESS_THRESHOLD = timedelta(hours=2)
ERROR_RATE_THRESHOLD = 0.01   # error rate target (<1%) — used as ratio check when possible
API_TIMEOUT_SECONDS = 5

def now_utc():
    return datetime.now(timezone.utc)

def write_alert(severity, message):
    ts = now_utc().isoformat()
    line = f"[{ts}] {severity.upper()}: {message}\n"
    with open(ALERT_LOG, "a", encoding="utf-8") as f:
        f.write(line)
    print(line.strip())

def safe_db_query(query, params=None):
    try:
        conn = psycopg2.connect(**DB_CONFIG, connect_timeout=5)
        cur = conn.cursor()
        cur.execute(query, params or ())
        res = cur.fetchone()
        cur.close()
        conn.close()
        return res
    except Exception as e:
        write_alert("critical", f"DB query failed: {e}")
        return None

def get_last_insert():
    res = safe_db_query("SELECT MAX(ts) FROM btc_price;")
    if not res:
        return None
    return res[0]  # can be None or datetime

def get_row_count_24h():
    res = safe_db_query("SELECT COUNT(*) FROM btc_price WHERE ts >= %s;", (now_utc() - timedelta(hours=24),))
    if not res:
        return None
    return int(res[0])

def parse_log_time(s):
    # expects leading "[ISO...]" from our logs; fallback to parsing first token
    s = s.strip()
    if not s:
        return None
    if s[0] == "[":
        try:
            ts = s.split("]")[0].lstrip("[")
            return datetime.fromisoformat(ts)
        except Exception:
            pass
    # fallback: try first token
    parts = s.split()
    try:
        return datetime.fromisoformat(parts[0])
    except Exception:
        return None

def count_errors_in_log(hours=24):
    cutoff = now_utc() - timedelta(hours=hours)
    log_path = PIPELINE_LOG
    if not os.path.exists(log_path):
        return 0
    count = 0
    total_lines = 0
    try:
        with open(log_path, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                total_lines += 1
                ts = parse_log_time(line)
                if ts is None:
                    # if no timestamp, assume recent (conservative)
                    ts = now_utc()
                # normalize naive to utc
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                if ts >= cutoff and ("ERROR" in line or '"event":"fetch_failed"' in line or '"event":"db_write_error"' in line):
                    count += 1
    except Exception as e:
        write_alert("warning", f"Could not read pipeline log: {e}")
        return 0
    return count, total_lines

def fetch_current_price():
    try:
        r = requests.get(COINGECKO_API, timeout=API_TIMEOUT_SECONDS)
        if r.status_code == 200:
            data = r.json()
            return float(data.get("bitcoin", {}).get("usd", 0.0))
        else:
            write_alert("warning", f"Price API non-200: {r.status_code}")
            return None
    except Exception as e:
        write_alert("warning", f"Price fetch failed: {e}")
        return None

def print_dashboard(last_insert, rows_24h, err_count, total_lines, price):
    li_str = last_insert.isoformat() if last_insert else "NONE"
    price_str = f"${price:.2f}" if price is not None else "N/A"
    print(f"[{now_utc().isoformat()}] last_insert={li_str} rows_24h={rows_24h} errors_24h={err_count}/{total_lines} price={price_str}")

def evaluate_and_alert(last_insert, err_count, total_lines, price):
    # Freshness
    if last_insert is None:
        write_alert("critical", "No data in btc_price table")
    else:
        if last_insert.tzinfo is None:
            last_insert = last_insert.replace(tzinfo=timezone.utc)
        age = now_utc() - last_insert
        if age > FRESHNESS_THRESHOLD:
            write_alert("critical", f"Pipeline dead: last insert {age} ago")
    # Error rate
    if total_lines and total_lines > 0:
        err_rate = err_count / total_lines if total_lines else 0
        if err_rate > ERROR_RATE_THRESHOLD:
            write_alert("warning", f"High error ratio in pipeline log: {err_rate:.3f}")
    # API check
    if price is None:
        write_alert("warning", "Price fetch returned no value")
    # DB check: space could be added (skipped here) — add later as needed

def main():
    last_insert = get_last_insert()
    rows_24h = get_row_count_24h()
    err_info = count_errors_in_log(hours=24)
    if isinstance(err_info, tuple):
        err_count, total_lines = err_info
    else:
        err_count, total_lines = 0, 0
    price = fetch_current_price()
    # print short dashboard
    print_dashboard(last_insert, rows_24h, err_count, total_lines, price)
    # evaluate conditions and write alerts
    evaluate_and_alert(last_insert, err_count, total_lines, price)

if __name__ == "__main__":
    main()

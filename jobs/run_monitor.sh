#!/bin/bash
cd /home/g-n-musa/dev/postgres-stack/btc_pipeline || exit 1
# activate venv
source venv/bin/activate
# run monitor and append to log
./scripts/monitor.py >> logs/monitor_console.log 2>&1

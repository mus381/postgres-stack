#!/bin/bash
cd /home/g-n-musa/dev/postgres-stack/btc_pipeline
source venv/bin/activate
python3 pipeline.py >> logs/pipeline.log 2>&1

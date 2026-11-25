#!/bin/bash
# 智擎商研 价格数据自动同步脚本
# 每天执行：拉取SMM最新数据 → 复制到项目 → 部署到HF Space
set -e

LOG="/Users/rhea/energy-report/sync_prices.log"
echo "[$(date '+%Y-%m-%d %H:%M:%S')] Starting price sync..." >> "$LOG"

# Step 1: Fetch latest SMM data
echo "[$(date '+%Y-%m-%d %H:%M:%S')] Fetching SMM data..." >> "$LOG"
/usr/bin/python3 /Users/rhea/Documents/Kapathy/commodities/fetch_smm.py >> "$LOG" 2>&1 || {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] WARNING: fetch_smm.py failed, using existing data" >> "$LOG"
}

# Step 2: Copy to energy-report seed-data
SRC="/Users/rhea/Documents/Kapathy/commodities/data/prices.db"
DST="/Users/rhea/energy-report/seed-data/prices.db"

if [ -f "$SRC" ]; then
    SRC_DATE=$(sqlite3 "$SRC" "SELECT MAX(date) FROM prices" 2>/dev/null || echo "unknown")
    DST_DATE=$(sqlite3 "$DST" "SELECT MAX(date) FROM prices" 2>/dev/null || echo "unknown")
    
    if [ "$SRC_DATE" != "$DST_DATE" ]; then
        cp "$SRC" "$DST"
        echo "[$(date '+%Y-%m-%d %H:%M:%S')] Copied prices.db ($SRC_DATE → was $DST_DATE)" >> "$LOG"
        
        # Step 3: Upload to HF Space
        echo "[$(date '+%Y-%m-%d %H:%M:%S')] Uploading to HF Space..." >> "$LOG"
        hf upload Rhea0419/energy-report "$DST" seed-data/prices.db --repo-type space >> "$LOG" 2>&1
        
        # Step 4: Trigger factory reboot
        echo "[$(date '+%Y-%m-%d %H:%M:%S')] Triggering rebuild..." >> "$LOG"
        hf spaces restart Rhea0419/energy-report --factory-reboot >> "$LOG" 2>&1
        
        echo "[$(date '+%Y-%m-%d %H:%M:%S')] Sync complete" >> "$LOG"
    else
        echo "[$(date '+%Y-%m-%d %H:%M:%S')] No new data (both at $SRC_DATE)" >> "$LOG"
    fi
else
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] ERROR: Source prices.db not found" >> "$LOG"
fi

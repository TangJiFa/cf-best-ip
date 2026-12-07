#!/usr/bin/env bash
# 一键重扫并发布：./update.sh <你的 Worker 域名>
set -e
HOST="${1:?用法: ./update.sh aa.example.xyz}"
cd "$(dirname "$0")"
python3 scan.py --host "$HOST" --speed 12 --out best.txt
git add best.txt README.md
git commit -m "update: $(date '+%Y-%m-%d %H:%M')" || { echo "内容无变化，跳过"; exit 0; }
git push
echo "已更新: https://raw.githubusercontent.com/TangJiFa/cf-best-ip/master/best.txt"

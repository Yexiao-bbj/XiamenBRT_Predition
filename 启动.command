#!/bin/sh
cd "$(dirname "$0")" || exit 1
if command -v python3 >/dev/null 2>&1; then
  exec python3 server.py --open "$@"
else
  echo "未找到 Python 3，请先安装 python3"
  exit 1
fi

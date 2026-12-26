#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BRT快2线到站采集 · 本地版服务（只用 Python 3 标准库，不需要 pip install）

作用：
  1. 把同目录的网页和 local-sdk.js 通过 http://127.0.0.1:8765 提供给浏览器；
  2. 把页面的每一次「出发 / 到达」实时追加写入电脑上的 CSV 文件。

用法：
  python3 server.py
  python3 server.py --csv "/path/to/你的记录.csv" --port 8765 --open
  python3 server.py --host 0.0.0.0        # 允许同一 WiFi 下的手机访问（手机端界面）
"""
import argparse
import csv
import json
import os
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, unquote

BASE = os.path.dirname(os.path.abspath(__file__))
FIELDS = ["批次", "序号", "类型", "方向", "起始站", "目标站", "开始时间", "结束时间", "时长秒", "时长"]
NUMERIC = {"序号", "时长秒"}
HTML_FILE = "BRT快2线到站采集.html"
BOARD_FILE = "BRT快2线_LED展示板.html"
STATIC = {
    "/": HTML_FILE,
    "/index.html": HTML_FILE,
    "/" + HTML_FILE: HTML_FILE,
    "/board": BOARD_FILE,
    "/board.html": BOARD_FILE,
    "/" + BOARD_FILE: BOARD_FILE,
    "/local-sdk.js": "local-sdk.js",
}

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


class CsvStore:
    """以 CSV 文件为唯一数据源；表头以文件实际表头为准，可接已有的 CSV。"""

    def __init__(self, path):
        self.path = os.path.abspath(path)
        self.lock = threading.Lock()
        parent = os.path.dirname(self.path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        if not os.path.exists(self.path):
            with open(self.path, "w", newline="", encoding="utf-8-sig") as f:
                csv.DictWriter(f, fieldnames=FIELDS).writeheader()
        with open(self.path, "r", newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            self.header = [str(h).lstrip("\ufeff").strip() for h in (reader.fieldnames or FIELDS) if h]
        if not self.header:
            self.header = list(FIELDS)

    def rows(self):
        with self.lock:
            with open(self.path, "r", newline="", encoding="utf-8-sig") as f:
                return [self._typed(dict(r)) for r in csv.DictReader(f)]

    @staticmethod
    def _typed(row):
        out = {}
        for k, v in row.items():
            if k is None:
                continue
            if v is None or v == "":
                out[k] = None
            elif k in NUMERIC:
                try:
                    out[k] = float(v) if "." in v else int(v)
                except (ValueError, TypeError):
                    out[k] = v
            else:
                out[k] = v
        return out

    @staticmethod
    def _flatten(properties):
        """把线上 SDK 的 {字段: {text/number/...: 值}} 结构摊平为字符串。"""
        flat = {}
        for key, value in (properties or {}).items():
            if isinstance(value, dict):
                val = ""
                for t in ("text", "number", "select", "date", "checkbox", "email", "phone_number"):
                    if t in value:
                        val = value[t]
                        break
            else:
                val = value
            if val is None:
                val = ""
            elif isinstance(val, bool):
                val = "true" if val else "false"
            elif isinstance(val, (list, dict)):
                val = json.dumps(val, ensure_ascii=False)
            elif not isinstance(val, str):
                val = str(val)
            flat[key] = val
        return flat

    def append(self, properties):
        flat = self._flatten(properties)
        row = {h: "" for h in self.header}
        for k, v in flat.items():
            if k in row:
                row[k] = v
        with self.lock:
            need_newline = False
            if os.path.getsize(self.path) > 0:
                with open(self.path, "rb") as f:
                    f.seek(-1, os.SEEK_END)
                    need_newline = f.read(1) not in (b"\n", b"\r")
            with open(self.path, "a", newline="", encoding="utf-8") as f:
                if need_newline:
                    f.write("\r\n")
                writer = csv.DictWriter(f, fieldnames=self.header, extrasaction="ignore")
                writer.writerow(row)
                f.flush()
        return row


def sort_rows(rows, sorts):
    for spec in reversed(sorts or []):
        prop = spec.get("property")
        if not prop or prop not in FIELDS and not any(prop in r for r in rows[:1]):
            continue
        desc = spec.get("direction") == "descending"

        def key(r):
            v = r.get(prop)
            if v is None:
                return (0, 0)
            if isinstance(v, (int, float)):
                return (1, v)
            try:
                return (1, float(v))
            except (ValueError, TypeError):
                return (2, str(v))

        rows.sort(key=key, reverse=desc)
    return rows


class Handler(BaseHTTPRequestHandler):
    store = None
    server_version = "BrtLocal/1.0"

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body, ctype):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8")

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def do_GET(self):
        u = urlparse(self.path)
        path = unquote(u.path)
        qs = parse_qs(u.query)
        store = self.store

        if path == "/api/health":
            self._json({"ok": True, "csv": store.path, "rows": len(store.rows()),
                        "fields": store.header})
            return
        if path == "/api/schema":
            props = []
            for i, name in enumerate(store.header):
                p = {"id": "f%d" % i, "name": name,
                     "type": "number" if name in NUMERIC else "text"}
                if name in NUMERIC:
                    p["config"] = {"decimalPlaces": 1 if name == "时长秒" else 0,
                                   "useSeparate": False}
                props.append(p)
            self._json({"id": "local_csv", "title": os.path.basename(store.path),
                        "properties": props})
            return
        if path == "/api/records.csv":
            with open(store.path, "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="brt_k2_records.csv"')
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if path == "/api/records":
            rows = store.rows()
            try:
                sorts = json.loads(qs.get("sorts", ["[]"])[0])
            except (ValueError, TypeError):
                sorts = []
            rows = sort_rows(rows, sorts)
            try:
                size = max(1, min(200, int(qs.get("pageSize", ["50"])[0])))
            except ValueError:
                size = 50
            try:
                offset = max(0, int(qs.get("startCursor", ["0"])[0]))
            except ValueError:
                offset = 0
            page = rows[offset:offset + size]
            end = offset + len(page)
            self._json({"results": page, "nextCursor": str(end), "hasMore": end < len(rows)})
            return
        name = STATIC.get(path)
        if name:
            fp = os.path.join(BASE, name)
            if os.path.isfile(fp):
                with open(fp, "rb") as f:
                    data = f.read()
                ctype = "text/html; charset=utf-8" if name.endswith(".html") else "application/javascript; charset=utf-8"
                self._send(200, data, ctype)
                return
        self._json({"error": "not found"}, 404)

    def do_POST(self):
        path = unquote(urlparse(self.path).path)
        if path != "/api/records":
            self._json({"error": "not found"}, 404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            self.store.append(payload.get("properties") or {})
            self._json({"ok": True})
        except Exception as e:
            self._json({"error": str(e)}, 500)


def main():
    ap = argparse.ArgumentParser(description="BRT快2线到站采集 · 本地 CSV 版")
    ap.add_argument("--csv", default=os.path.join(BASE, "data", "brt_k2_records.csv"),
                    help="要连接的 CSV 文件路径（默认同目录 data/brt_k2_records.csv）")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1", help="0.0.0.0 可供局域网手机访问")
    ap.add_argument("--open", action="store_true", help="启动后自动打开浏览器")
    a = ap.parse_args()

    store = CsvStore(a.csv)
    Handler.store = store
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    url = "http://127.0.0.1:%d/" % a.port
    print("=" * 58)
    print(" BRT快2线到站采集 · 本地版已启动")
    print(" 采集页面  : " + url)
    print(" LED展示板 : " + url + "board")
    print(" CSV 数据库: " + store.path)
    print(" 现有记录数: %d 条" % len(store.rows()))
    print(" 表头字段  : " + ", ".join(store.header))
    if a.host == "0.0.0.0":
        print(" 手机访问  : http://<电脑局域网IP>:%d/ （需同一 WiFi）" % a.port)
    print(" 按 Ctrl+C 停止；每次点击都会即时写入上面的 CSV")
    print("=" * 58, flush=True)
    if a.open:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。数据已保存在 " + store.path)
        srv.server_close()


if __name__ == "__main__":
    main()

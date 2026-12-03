"""
PhD Finder - local web app.  Run:  python app.py   then open http://localhost:8765

* Serves the UI from ./static
* /api/jobs      all collected AI PhD openings (JSON)
* /api/status    refresh progress + last refresh time
* /api/rates     live exchange rates (ECB via frankfurter.dev) for INR conversion
* POST /api/refresh  start a refresh now
* Auto-refreshes in the background every REFRESH_HOURS while running.
"""
from __future__ import annotations

import json
import re
import mimetypes
import os
import sys
import threading
import time
import urllib.request
import webbrowser
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import scraper

PORT = int(os.environ.get("PHD_PORT", 8765))
REFRESH_HOURS = 12
STATIC = Path(__file__).resolve().parent / "static"
_rates_cache = {"t": 0, "data": None}


def jobs_json() -> list[dict]:
    con = scraper.db()
    rows = [dict(r) for r in con.execute("SELECT * FROM jobs WHERE ai_score >= ? ORDER BY COALESCE(deadline,'9999') ASC", (scraper.MIN_AI_SCORE,))]
    con.close()
    # the same job is often posted on several boards: keep one (prefer the copy with a deadline and the most text)
    rows.sort(key=lambda r: (r["deadline"] is None, -len(r["description"] or "")))
    seen, out = set(), []
    for r in rows:
        key = (re.sub(r"[^a-z0-9]+", " ", (r["title"] or "").lower()).strip()[:90],
               re.sub(r"[^a-z0-9]+", " ", (r["org"] or "").lower()).strip()[:25])
        if key in seen:
            continue
        seen.add(key)
        r["supervisors"] = json.loads(r["supervisors"] or "[]")
        r["ai_tags"] = json.loads(r["ai_tags"] or "[]")
        r["core_ai"] = r["ai_score"] >= scraper.CORE_AI_SCORE
        out.append(r)
    out.sort(key=lambda r: r["deadline"] or "9999")
    return out


def status_json() -> dict:
    con = scraper.db()
    last = scraper.meta_get(con, "last_refresh")
    n = con.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    con.close()
    p = scraper.PROGRESS
    return {"last_refresh": last, "count": n, "running": p["running"], "stage": p["stage"],
            "done": p["done"], "total": p["total"], "found": p["found"], "log": p["log"][-12:],
            "next_auto_hours": REFRESH_HOURS}


def rates_json() -> dict:
    if _rates_cache["data"] and time.time() - _rates_cache["t"] < 6 * 3600:
        return _rates_cache["data"]
    try:
        # ECB reference rates (official) for every currency the ECB publishes
        url = "https://api.frankfurter.dev/v1/latest?base=EUR"
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": scraper.UA}), timeout=15) as r:
            d = json.loads(r.read())
        d["rates"]["EUR"] = 1.0
        # The ECB does not publish TWD, AED or SAR: fill only those from a second free feed
        missing = [c for c in ("TWD", "AED", "SAR") if c not in d["rates"]]
        if missing:
            try:
                with urllib.request.urlopen(urllib.request.Request("https://open.er-api.com/v6/latest/EUR",
                                                                   headers={"User-Agent": scraper.UA}), timeout=15) as r:
                    extra = json.loads(r.read()).get("rates", {})
                for c in missing:
                    if c in extra:
                        d["rates"][c] = extra[c]
            except Exception:
                pass
            if "AED" not in d["rates"] and "USD" in d["rates"]:
                d["rates"]["AED"] = d["rates"]["USD"] * 3.6725  # dirham is pegged to the US dollar
        _rates_cache.update(t=time.time(), data=d)
    except Exception:
        if not _rates_cache["data"]:
            return {"date": None, "rates": {}}
    return _rates_cache["data"]


def start_refresh():
    if not scraper.PROGRESS["running"]:
        threading.Thread(target=scraper.refresh_all, daemon=True).start()
        return True
    return False


def auto_refresher():
    while True:
        con = scraper.db()
        last = scraper.meta_get(con, "last_refresh")
        con.close()
        due = (not last) or datetime.fromisoformat(last) < datetime.now(timezone.utc) - timedelta(hours=REFRESH_HOURS)
        if due and not scraper.PROGRESS["running"]:
            scraper.refresh_all()
        time.sleep(15 * 60)


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body: bytes, ctype="application/json; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/jobs":
            return self._json(jobs_json())
        if path == "/api/status":
            return self._json(status_json())
        if path == "/api/rates":
            return self._json(rates_json())
        if path == "/data/site.json":  # tells the page it is talking to this live server, not the static site
            return self._json({"local": True})
        if path == "/":
            path = "/index.html"
        f = (STATIC / path.lstrip("/")).resolve()
        if STATIC in f.parents and f.is_file():
            ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype.endswith(("json", "javascript")):
                ctype += "; charset=utf-8"
            return self._send(200, f.read_bytes(), ctype)
        self._send(404, b'{"error":"not found"}')

    def do_POST(self):
        if self.path == "/api/refresh":
            return self._json({"started": start_refresh()})
        self._send(404, b'{"error":"not found"}')

    def log_message(self, *a):
        pass


def main():
    if os.environ.get("PHD_NO_AUTO") != "1" and "--no-auto" not in sys.argv:
        threading.Thread(target=auto_refresher, daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://localhost:{PORT}"
    print(f"PhD Finder running at {url}  (Ctrl+C to stop)", flush=True)
    if os.environ.get("PHD_NO_BROWSER") != "1" and "--no-browser" not in sys.argv:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

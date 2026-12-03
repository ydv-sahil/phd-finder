"""
Build the online (static, password-locked) version of PhD Finder for GitHub Pages.

  SITE_PASSWORD=... python build_site.py              collect the latest openings, then build site/
  SITE_PASSWORD=... python build_site.py --no-scrape  only rebuild site/ from the existing phd.db
  python build_site.py --no-scrape --allow-plain      local test without encryption (never publish this)

site/ contains only the page code (index.html, app.js, style.css) plus data/*.bin files.
Every data file (openings, status, rates and all guide content) is encrypted with
AES-256-CTR and a key derived from SITE_PASSWORD with PBKDF2-SHA256 (OpenSSL format).
The page asks for the password and decrypts in the browser with the Web Crypto API.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import app
import scraper

BASE = Path(__file__).resolve().parent
OUT = BASE / "site"
ITER = 200_000
PAGE_FILES = ["index.html", "app.js", "style.css"]
GUIDE_FILES = ["countries", "programs", "internships", "roadmap"]


def find_openssl() -> str:
    exe = shutil.which("openssl")
    if exe:
        return exe
    for p in (r"C:\Program Files\Git\usr\bin\openssl.exe", r"C:\Program Files\Git\mingw64\bin\openssl.exe"):
        if Path(p).exists():
            return p
    sys.exit("openssl not found (it comes with Git for Windows and with GitHub's Ubuntu runners)")


def encrypt(data: bytes, out: Path, password: str, openssl: str) -> None:
    subprocess.run([openssl, "enc", "-aes-256-ctr", "-pbkdf2", "-iter", str(ITER), "-md", "sha256", "-salt",
                    "-out", str(out), "-pass", "env:SITE_PASSWORD"],
                   input=data, env={**os.environ, "SITE_PASSWORD": password}, check=True)


def main() -> None:
    password = os.environ.get("SITE_PASSWORD", "")
    plain = "--allow-plain" in sys.argv
    if not password and not plain:
        sys.exit("SITE_PASSWORD is not set: refusing to publish the site unencrypted.")
    if password and len(password) < 10:
        sys.exit("SITE_PASSWORD is too short: use at least 10 characters.")

    if "--no-scrape" not in sys.argv:
        scraper.refresh_all()

    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "data").mkdir(parents=True)
    for f in PAGE_FILES:
        shutil.copy2(BASE / "static" / f, OUT / f)

    status = app.status_json()
    status.update(running=False, stage="idle", log=[], next_auto_hours=24)
    payload = {"jobs": app.jobs_json(), "status": status, "rates": app.rates_json()}
    for name in GUIDE_FILES:
        payload[name] = json.loads((BASE / "static" / f"{name}.json").read_text(encoding="utf-8"))

    openssl = None if plain else find_openssl()
    for name, obj in payload.items():
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        if plain:
            (OUT / "data" / f"{name}.json").write_bytes(raw)
        else:
            encrypt(raw, OUT / "data" / f"{name}.bin", password, openssl)

    (OUT / "data" / "site.json").write_text(json.dumps({"encrypted": not plain, "iter": ITER}), encoding="utf-8")
    (OUT / ".nojekyll").write_text("", encoding="utf-8")       # serve files as-is
    (OUT / "robots.txt").write_text("User-agent: *\nDisallow: /\n", encoding="utf-8")
    mode = "PLAIN (local test only)" if plain else "encrypted"
    print(f"Built site/ ({mode}) with {len(payload['jobs'])} postings, last refresh {status['last_refresh']}", flush=True)


if __name__ == "__main__":
    main()

#!/bin/sh
set -eu

DB_PATH="${SAUDI_LAWS_DB:-/app/build/saudi-laws.db}"
QUALITY_PATH="${DB_PATH}.quality.json"
DB_DIR="$(dirname "$DB_PATH")"
mkdir -p "$DB_DIR"

# If a remote release DB URL (e.g., Cloudflare R2 or Worker /internal/db/...) is provided,
# download & decompress once at startup so Docker images stay tiny and Railway/Render stay 100% identical.
if [ -n "${SAUDI_LAWS_DB_URL:-}" ]; then
  echo "[entrypoint] Bootstrapping database from SAUDI_LAWS_DB_URL..."
  python - <<'PY'
import gzip
import hashlib
import json
import os
import shutil
import sys
import urllib.request
from pathlib import Path

db_url = os.environ["SAUDI_LAWS_DB_URL"].strip()
quality_url = os.environ.get("SAUDI_LAWS_QUALITY_URL", "").strip()
manifest_url = os.environ.get("SAUDI_LAWS_MANIFEST_URL", "").strip()
token = os.environ.get("QARINA_INTERNAL_TOKEN", "").strip()
db_path = Path(os.environ.get("SAUDI_LAWS_DB", "/app/build/saudi-laws.db"))
quality_path = Path(f"{db_path}.quality.json")
marker_path = Path(f"{db_path}.sha256")

def fetch(url: str, dest: Path) -> None:
    headers = {"User-Agent": "saudi-laws-bootstrap/1.0"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(req, timeout=180) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f, length=1024 * 1024)
    tmp.replace(dest)

expected_sha = ""
if manifest_url:
    mpath = db_path.parent / "manifest.json"
    fetch(manifest_url, mpath)
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    expected_sha = manifest.get("db_sha256", "")
    if expected_sha and db_path.exists() and marker_path.exists() and marker_path.read_text().strip() == expected_sha:
        print(f"[entrypoint] Existing DB matches manifest sha256={expected_sha[:12]}, skipping download.")
        sys.exit(0)

tmp_db = db_path.with_suffix(".db.new")
headers = {"User-Agent": "saudi-laws-bootstrap/1.0"}
if token:
    headers["Authorization"] = f"Bearer {token}"
req = urllib.request.Request(db_url, headers=headers)

h = hashlib.sha256()
if db_url.endswith(".gz"):
    with urllib.request.urlopen(req, timeout=300) as resp, gzip.GzipFile(fileobj=resp) as gz, open(tmp_db, "wb") as dst:
        while True:
            chunk = gz.read(1024 * 1024)
            if not chunk:
                break
            dst.write(chunk)
            h.update(chunk)
elif db_url.endswith(".zst"):
    import zstandard as zstd
    raw_archive = db_path.parent / "saudi-laws.db.zst"
    fetch(db_url, raw_archive)
    with open(raw_archive, "rb") as src, open(tmp_db, "wb") as dst:
        zstd.ZstdDecompressor().copy_stream(src, dst)
    raw_archive.unlink(missing_ok=True)
    with open(tmp_db, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
else:
    with urllib.request.urlopen(req, timeout=300) as resp, open(tmp_db, "wb") as dst:
        while True:
            chunk = resp.read(1024 * 1024)
            if not chunk:
                break
            dst.write(chunk)
            h.update(chunk)

actual_sha = h.hexdigest()
if expected_sha and actual_sha != expected_sha:
    tmp_db.unlink(missing_ok=True)
    raise SystemExit(f"[entrypoint] SHA256 mismatch: expected {expected_sha}, got {actual_sha}")

tmp_db.replace(db_path)
marker_path.write_text(actual_sha, encoding="utf-8")
print(f"[entrypoint] Database ready: {db_path} ({db_path.stat().st_size / (1024*1024):.1f} MB, sha256={actual_sha[:12]})")

if quality_url:
    fetch(quality_url, quality_path)
    print(f"[entrypoint] Quality manifest ready: {quality_path}")
PY
fi

if [ ! -f "$DB_PATH" ]; then
  echo "[entrypoint] ERROR: Database not found at $DB_PATH and SAUDI_LAWS_DB_URL not set." >&2
  exit 1
fi

if [ ! -f "$QUALITY_PATH" ]; then
  echo "[entrypoint] Generating quality manifest..."
  python -m saudi_laws.quality "$DB_PATH"
fi

exec saudi-laws-web --port "${PORT:-8000}"

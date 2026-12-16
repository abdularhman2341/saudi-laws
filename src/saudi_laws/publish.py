"""Unified release builder: builds saudi-laws.db, quality manifest, optional clean-data export,
compressed DB archive (.zst or .gz) + manifest.json, and optional Cloudflare R2 upload.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import quality as quality_mod
from .store import build as build_store


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def compress_db(db_path: Path, fmt: str = "auto") -> Path:
    """Compress SQLite DB to .zst (if zstandard installed and requested) or .gz."""
    use_zst = False
    if fmt == "zst":
        use_zst = True
    elif fmt == "auto":
        try:
            import zstandard  # noqa: F401
            use_zst = True
        except ImportError:
            use_zst = False

    if use_zst:
        import zstandard as zstd

        out = db_path.with_suffix(".db.zst")
        cctx = zstd.ZstdCompressor(level=9, threads=-1)
        with open(db_path, "rb") as src, open(out, "wb") as dst:
            cctx.copy_stream(src, dst)
        return out

    out = db_path.with_suffix(".db.gz")
    with open(db_path, "rb") as src, gzip.open(out, "wb", compresslevel=6) as dst:
        shutil.copyfileobj(src, dst, length=1024 * 1024)
    return out


def build_release(
    data_dir: Path,
    db_path: Path,
    *,
    skip_build: bool = False,
    export_clean: bool = False,
    clean_exporter: Path | None = None,
    compress: str = "gz",
    upload_r2_bucket: str | None = None,
) -> dict:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    counts: dict = {}
    if not skip_build:
        counts = build_store(data_dir, db_path)

    q_path = Path(f"{db_path}.quality.json")
    q_path.unlink(missing_ok=True)
    quality_mod.precompute(str(db_path))
    q = json.loads(q_path.read_text(encoding="utf-8"))

    clean_ok = False
    if export_clean:
        exporter = clean_exporter or (db_path.resolve().parent.parent.parent / "tools" / "export_clean_dataset.py")
        if exporter.exists():
            subprocess.run([sys.executable, str(exporter)], check=True)
            clean_ok = True

    archive_path = compress_db(db_path, fmt=compress)
    db_sha = _sha256(db_path)
    archive_sha = _sha256(archive_path)

    manifest = {
        "version": datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%SZ"),
        "built_at": datetime.now(timezone.utc).isoformat(),
        "db_file": db_path.name,
        "db_bytes": db_path.stat().st_size,
        "db_sha256": db_sha,
        "archive_file": archive_path.name,
        "archive_bytes": archive_path.stat().st_size,
        "archive_sha256": archive_sha,
        "quality_file": q_path.name,
        "withheld_count": len(q.get("withheld", {})),
        "ocr_count": len(q.get("ocr", [])),
        "counts": counts,
        "clean_exported": clean_ok,
    }
    manifest_path = db_path.parent / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    uploaded: list[str] = []
    if upload_r2_bucket:
        for local_file in (archive_path, q_path, manifest_path):
            cmd = ["npx", "wrangler", "r2", "object", "put", f"{upload_r2_bucket}/{local_file.name}", "--file", str(local_file), "--remote"]
            subprocess.run(cmd, check=True)
            uploaded.append(f"{upload_r2_bucket}/{local_file.name}")

    manifest["uploaded"] = uploaded
    return manifest

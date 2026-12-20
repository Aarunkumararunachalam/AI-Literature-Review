"""
Safe diagnostic probe for ScholarForge AI's Supabase Storage adapter.

Never prints API keys, JWTs, or secret values.
Run from backend/:
    python scripts/check_supabase_storage.py
"""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import settings  # noqa: E402
from app.services.storage_service import (  # noqa: E402
    StorageError,
    SupabaseStorageAdapter,
    classify_supabase_key_format,
)


def main() -> int:
    url_set = bool((settings.SUPABASE_URL or "").strip())
    key_raw = (settings.SUPABASE_SERVICE_ROLE_KEY or "").strip()
    key_fmt = classify_supabase_key_format(key_raw)
    bucket = (settings.SUPABASE_STORAGE_BUCKET or "scholarforge-files").strip()

    print("=== Supabase Storage Safe Diagnostic ===")
    print(f"STORAGE_BACKEND            : {settings.STORAGE_BACKEND}")
    print(f"SUPABASE_URL configured    : {url_set}")
    print(f"SUPABASE_STORAGE_BUCKET    : {bucket}")
    print(f"SUPABASE_SERVICE_ROLE_KEY  : configured={bool(key_raw)}, format={key_fmt}")
    print(
        f"Auth header strategy       : "
        f"{'apikey + Authorization: Bearer (legacy JWT)' if key_fmt == 'legacy_jwt' else 'apikey only (no Bearer)'}"
    )

    if not url_set or not key_raw:
        print("RESULT: SKIPPED (SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY is unset).")
        return 2

    if key_fmt == "sb_publishable":
        print("RESULT: FAILED (publishable key cannot bypass private bucket RLS; use sb_secret_... or legacy service_role JWT).")
        return 1

    adapter = SupabaseStorageAdapter()
    probe_key = f"__diagnostics__/probe_{uuid.uuid4().hex}.txt"
    payload = b"scholarforge-supabase-storage-diagnostic-ok"
    uploaded = False

    try:
        print(f"1. Uploading probe object  : {probe_key} (x-upsert=false)")
        adapter.upload_bytes(probe_key, payload, "text/plain", upsert=False)
        uploaded = True
        print("   Upload                  : OK")

        exists = adapter.object_exists(probe_key)
        print(f"2. Exists check (HEAD)     : {exists}")
        if not exists:
            print("RESULT: FAILED (uploaded object not reported as existing).")
            return 1

        downloaded = adapter.download_bytes(probe_key)
        match = downloaded == payload
        print(f"3. Download & verify bytes : match={match} ({len(downloaded or b'')} bytes)")
        if not match:
            print("RESULT: FAILED (downloaded payload did not match uploaded bytes).")
            return 1

        print("RESULT: PASSED (private bucket upload, exists check, download, and cleanup all succeeded).")
        return 0
    except StorageError as exc:
        print(f"RESULT: FAILED — {exc}")
        return 1
    except Exception as exc:
        print(f"RESULT: FAILED — unexpected {type(exc).__name__}: {exc}")
        return 1
    finally:
        if uploaded:
            deleted = adapter.delete_object(probe_key)
            print(f"4. Cleanup delete          : ok={deleted}")


if __name__ == "__main__":
    raise SystemExit(main())

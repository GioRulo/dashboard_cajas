import os
import logging
import requests
from datetime import datetime, timedelta, timezone

log = logging.getLogger("objstore")

SIDECAR     = "http://127.0.0.1:1106"
ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp4", ".mov"}


def _bucket() -> str | None:
    return os.environ.get("DEFAULT_OBJECT_STORAGE_BUCKET_ID", "").strip() or None


def gcs_enabled() -> bool:
    return _bucket() is not None


def _get_google_token() -> str:
    r = requests.post(
        f"{SIDECAR}/token",
        json={
            "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange",
            "subject_token_type": "access_token",
            "audience": "replit",
        },
        timeout=5,
    )
    r.raise_for_status()
    return r.json()["access_token"]


def _signed_url(blob_name: str, method: str = "GET", ttl_sec: int = 7200) -> str | None:
    bucket = _bucket()
    if not bucket:
        return None
    expires_at = (datetime.now(timezone.utc) + timedelta(seconds=ttl_sec)).isoformat()
    try:
        r = requests.post(
            f"{SIDECAR}/object-storage/signed-object-url",
            json={
                "bucket_name": bucket,
                "object_name": blob_name,
                "method": method,
                "expires_at": expires_at,
            },
            timeout=5,
        )
        r.raise_for_status()
        return r.json()["signed_url"]
    except Exception as e:
        log.error(f"signed_url error: {e}")
        return None


def gcs_upload(machine_id: int, filename: str, data: bytes, content_type: str):
    blob_name = f"machines/{machine_id}/{filename}"
    url = _signed_url(blob_name, method="PUT", ttl_sec=300)
    if not url:
        return None
    try:
        r = requests.put(url, data=data,
                         headers={"Content-Type": content_type}, timeout=60)
        r.raise_for_status()
        return blob_name
    except Exception as e:
        log.error(f"upload error: {e}")
        return None


def gcs_list(machine_id: int) -> list:
    bucket = _bucket()
    if not bucket:
        return []
    prefix = f"machines/{machine_id}/"
    files = []
    try:
        token = _get_google_token()
        r = requests.get(
            f"https://storage.googleapis.com/storage/v1/b/{bucket}/o",
            params={"prefix": prefix, "fields": "items(name)"},
            headers={"Authorization": f"Bearer {token}"},
            timeout=10,
        )
        r.raise_for_status()
        for item in r.json().get("items", []):
            name = item["name"][len(prefix):]
            if not name:
                continue
            ext = os.path.splitext(name)[1].lower()
            if ext not in ALLOWED_EXT:
                continue
            url = _signed_url(item["name"], method="GET", ttl_sec=7200)
            files.append({
                "name": name,
                "url": url or "",
                "type": "video" if ext in (".mp4", ".mov") else "image",
            })
    except Exception as e:
        log.error(f"list error: {e}")
    return sorted(files, key=lambda x: x["name"])


def gcs_delete(machine_id: int, filename: str) -> bool:
    bucket = _bucket()
    if not bucket:
        return False
    blob_name = f"machines/{machine_id}/{filename}"
    encoded  = requests.utils.quote(blob_name, safe="")
    try:
        token = _get_google_token()
        r = requests.delete(
            f"https://storage.googleapis.com/storage/v1/b/{bucket}/o/{encoded}",
            headers={"Authorization": f"Bearer {token}"},
            timeout=10,
        )
        r.raise_for_status()
        return True
    except Exception as e:
        log.error(f"delete error: {e}")
        return False


def gcs_signed_url(machine_id: int, filename: str) -> str | None:
    blob_name = f"machines/{machine_id}/{filename}"
    return _signed_url(blob_name, method="GET", ttl_sec=7200)

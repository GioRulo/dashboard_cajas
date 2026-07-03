import os
import json
import logging
from datetime import timedelta

log = logging.getLogger("gcs")

ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp4", ".mov"}


def gcs_enabled() -> bool:
    return bool(
        os.getenv("GCS_SERVICE_ACCOUNT_JSON", "").strip()
        and os.getenv("GCS_BUCKET_NAME", "").strip()
    )


def _get_bucket():
    key_json = os.getenv("GCS_SERVICE_ACCOUNT_JSON", "").strip()
    bucket_name = os.getenv("GCS_BUCKET_NAME", "").strip()
    if not key_json or not bucket_name:
        return None
    try:
        from google.cloud import storage
        from google.oauth2 import service_account
        info = json.loads(key_json)
        creds = service_account.Credentials.from_service_account_info(
            info,
            scopes=["https://www.googleapis.com/auth/cloud-platform"]
        )
        client = storage.Client(credentials=creds, project=info.get("project_id"))
        return client.bucket(bucket_name)
    except Exception as e:
        log.error(f"GCS init error: {e}")
        return None


def gcs_upload(machine_id: int, filename: str, data: bytes, content_type: str):
    bucket = _get_bucket()
    if bucket is None:
        return None
    blob_name = f"machines/{machine_id}/{filename}"
    try:
        blob = bucket.blob(blob_name)
        blob.upload_from_string(data, content_type=content_type)
        return blob_name
    except Exception as e:
        log.error(f"GCS upload error: {e}")
        return None


def gcs_list(machine_id: int) -> list:
    bucket = _get_bucket()
    if bucket is None:
        return []
    prefix = f"machines/{machine_id}/"
    files = []
    try:
        for blob in bucket.list_blobs(prefix=prefix):
            name = blob.name[len(prefix):]
            if not name:
                continue
            ext = os.path.splitext(name)[1].lower()
            if ext not in ALLOWED_EXT:
                continue
            url = blob.generate_signed_url(
                expiration=timedelta(hours=2),
                method="GET",
                version="v4"
            )
            files.append({
                "name": name,
                "url": url,
                "type": "video" if ext in (".mp4", ".mov") else "image"
            })
    except Exception as e:
        log.error(f"GCS list error: {e}")
    return sorted(files, key=lambda x: x["name"])


def gcs_delete(machine_id: int, filename: str) -> bool:
    bucket = _get_bucket()
    if bucket is None:
        return False
    blob_name = f"machines/{machine_id}/{filename}"
    try:
        bucket.blob(blob_name).delete()
        return True
    except Exception as e:
        log.error(f"GCS delete error: {e}")
        return False


def gcs_signed_url(machine_id: int, filename: str):
    bucket = _get_bucket()
    if bucket is None:
        return None
    blob_name = f"machines/{machine_id}/{filename}"
    try:
        blob = bucket.blob(blob_name)
        return blob.generate_signed_url(
            expiration=timedelta(hours=2),
            method="GET",
            version="v4"
        )
    except Exception as e:
        log.error(f"GCS signed URL error: {e}")
        return None

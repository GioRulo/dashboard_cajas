import os
import json
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

SETTINGS_FILE = Path(__file__).parent / "settings.json"

_cache: dict = {}


def _load():
    global _cache
    try:
        _cache = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except Exception:
        _cache = {"db": {}, "ai": {}, "infobox": {}}


def save_settings(data: dict):
    global _cache
    _cache = data
    SETTINGS_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def get_setting(section: str, key: str, env_key: str = None, default: str = "") -> str:
    val = (_cache.get(section) or {}).get(key) or ""
    if val:
        return str(val)
    if env_key:
        return os.getenv(env_key) or default
    return default


def get_raw_settings() -> dict:
    return json.loads(json.dumps(_cache))


def get_conn_str() -> str:
    database = get_setting("db", "database", "AZURE_SQL_DB")
    user     = get_setting("db", "user",     "AZURE_SQL_USER")
    password = get_setting("db", "password", "AZURE_SQL_PASS")

    server  = get_setting("db", "server", "AZURE_SQL_SERVER")
    if os.getenv("USE_SSH_TUNNEL", "").lower() == "true":
        encrypt = "yes"
        trust   = "yes"
    else:
        encrypt = "yes"
        trust   = "no"

    return (
        "DRIVER={ODBC Driver 18 for SQL Server};"
        f"SERVER=tcp:{server},1433;"
        f"DATABASE={database};"
        f"UID={user};"
        f"PWD={password};"
        f"Encrypt={encrypt};"
        f"TrustServerCertificate={trust};"
        "Connection Timeout=10;"
    )


def get_conn_params() -> dict:
    """Return connection parameters as a dict for pytds (pure-Python TDS driver)."""
    import ssl as _ssl
    _paths = _ssl.get_default_verify_paths()
    _cafile = _paths.cafile or _paths.openssl_cafile or "/etc/ssl/certs/ca-certificates.crt"
    return {
        "server":        get_setting("db", "server",   "AZURE_SQL_SERVER"),
        "database":      get_setting("db", "database", "AZURE_SQL_DB"),
        "user":          get_setting("db", "user",     "AZURE_SQL_USER"),
        "password":      get_setting("db", "password", "AZURE_SQL_PASS"),
        "port":          1433,
        "login_timeout": 10,
        "cafile":        _cafile,
        "validate_host": False,
    }


_load()

# Legacy alias (static snapshot used only if nothing else changed at boot)
CONN_STR = get_conn_str()

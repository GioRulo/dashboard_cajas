#!/usr/bin/env bash
set -e

DRIVER_SO="/home/runner/msodbcsql18/opt/microsoft/msodbcsql18/lib64/libmsodbcsql-18.4.so.1.1"
ODBC_INI_DIR="/home/runner/.odbc"
OPENSSL_LIB="/nix/store/5xmcl9wr18g6ym3dh3363hv8hp6jyxqd-openssl-3.4.1/lib"

# --- Instalar driver ODBC si no existe ---
if [ ! -f "$DRIVER_SO" ]; then
    echo "[start.sh] Driver ODBC no encontrado, instalando..."
    WORK_DIR="/home/runner/msodbcsql18"
    mkdir -p "$WORK_DIR"
    SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
    dpkg-deb -x "$SCRIPT_DIR/vendor/msodbcsql18.deb" "$WORK_DIR"
    echo "[start.sh] Driver extraído en $WORK_DIR"
fi

# --- Crear odbcinst.ini si no existe ---
mkdir -p "$ODBC_INI_DIR"
if [ ! -f "$ODBC_INI_DIR/odbcinst.ini" ]; then
    cat > "$ODBC_INI_DIR/odbcinst.ini" << EOF
[ODBC Driver 18 for SQL Server]
Description=Microsoft ODBC Driver 18 for SQL Server
Driver=${DRIVER_SO}
UsageCount=1
EOF
    echo "[start.sh] odbcinst.ini creado."
fi

# --- Configurar DNS override para túnel SSH (si aplica) ---
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
DNS_OVERRIDE_SO="${SCRIPT_DIR}/dns_override.so"

if [ "${USE_SSH_TUNNEL}" = "true" ] && [ -f "$DNS_OVERRIDE_SO" ]; then
    SQL_SERVER=$(python3 -c "import json,sys; d=json.load(open('${SCRIPT_DIR}/settings.json')); print(d.get('db',{}).get('server',''))" 2>/dev/null || echo "")
    if [ -n "$SQL_SERVER" ]; then
        export DNS_OVERRIDE_HOST="$SQL_SERVER"
        export DNS_OVERRIDE_DEST="127.0.0.1"
        echo "[start.sh] DNS override: ${SQL_SERVER} → 127.0.0.1"
    fi
fi

# --- Arrancar aplicación ---
echo "[start.sh] Iniciando app..."
export ODBCSYSINI="$ODBC_INI_DIR"

if [ "${USE_SSH_TUNNEL}" = "true" ] && [ -f "$DNS_OVERRIDE_SO" ]; then
    export LD_PRELOAD="${DNS_OVERRIDE_SO}:${OPENSSL_LIB}/libssl.so.3:${OPENSSL_LIB}/libcrypto.so.3"
else
    export LD_PRELOAD="${OPENSSL_LIB}/libssl.so.3:${OPENSSL_LIB}/libcrypto.so.3"
fi

exec python app.py

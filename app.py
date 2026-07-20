import os

from flask import Flask, jsonify, render_template, send_from_directory, abort, request, session, redirect, url_for
import pytds
import time
from datetime import datetime, date, timedelta
from dotenv import load_dotenv
from services.ai_providers import chat
from services.gcs import gcs_enabled, gcs_upload, gcs_list, gcs_delete, gcs_signed_url
from werkzeug.utils import secure_filename


load_dotenv(override=True)

from config import CONN_STR, get_conn_str, get_conn_params, get_setting, save_settings, get_raw_settings, _load as reload_settings_cache

import csv
import json
import shutil
import logging
import threading
import socket
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed
from logging.handlers import TimedRotatingFileHandler




# =========================
# LOGGING
# =========================

def setup_logging():
    os.makedirs("logs", exist_ok=True)

    root = logging.getLogger()
    root.setLevel(logging.INFO)

    fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")

    fh = TimedRotatingFileHandler(
        "logs/dashboard.log",
        when="midnight",
        interval=1,
        backupCount=14,
        encoding="utf-8"
    )
    fh.setLevel(logging.INFO)
    fh.setFormatter(fmt)

    ch = logging.StreamHandler()
    ch.setLevel(logging.INFO)
    ch.setFormatter(fmt)

    root.handlers.clear()
    root.addHandler(fh)
    root.addHandler(ch)


setup_logging()
log = logging.getLogger("dashboard")

app = Flask(__name__)
app.secret_key = os.getenv("SESSION_SECRET", "infobox-secret-ipsl-2026")
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0

# Token de recarga forzada — se incrementa desde el panel admin
_reload_token: int = int(time.time())


@app.after_request
def _no_cache_html_assets(resp):
    """Evita que el navegador (incl. el iframe del preview) sirva HTML/JS/CSS
    en caché tras un cambio. Los medios y demás recursos no se tocan."""
    ctype = (resp.headers.get("Content-Type") or "").lower()
    if ("text/html" in ctype
            or "javascript" in ctype
            or "text/css" in ctype):
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        resp.headers["Pragma"] = "no-cache"
        resp.headers["Expires"] = "0"
    return resp


# =========================
# PATHS / DIRS
# =========================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

UPLOADS_DIR = os.path.join(BASE_DIR, "uploads")
MACHINES_MEDIA_DIR = os.path.join(UPLOADS_DIR, "machines")

DATA_DIR = os.path.join(BASE_DIR, "data")
TICKER_CSV = os.path.join(DATA_DIR, "ticker.csv")
MACHINES_CFG_JSON = os.path.join(DATA_DIR, "infobox_machines.json")

os.makedirs(MACHINES_MEDIA_DIR, exist_ok=True)
os.makedirs(DATA_DIR, exist_ok=True)

ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp4", ".mov"}


# =========================
# CACHE
# =========================

CACHE_LOCK = threading.Lock()

DATA_CACHE = {
    "machines": [],
    "mini": {"maquinas": []},
    "ai": {},
    "targets": {},            # {machine_id: {...}}
    "microbench": {},         # {machine_id: {...}}
    "part_p75": {},           # {machine_id: {...}}
    "last_update": None,
    "last_update_ts": None,
    "last_latency_ms": None,
    "last_sql_ms": None,
    "errors": []
}

TARGETS_STATE = {}   # {machine_id: last_idCorridaActual}

UPDATE_INTERVAL_SEC = 4

# Tope de descuento por paro de comida (la comida oficial dura 30 min)
COMIDA_DESCUENTO_MAX_SEG = 30 * 60
MACHINE_LIST_REFRESH_SEC = 60
MAX_WORKERS = 8

# El servidor Replit corre en UTC. El SQL Server guarda timestamps en hora local
# de México (CST = UTC-6, permanente desde 2023). Este offset convierte UTC → local.
MEXICO_UTC_OFFSET = timedelta(hours=-6)

# IP pública del servidor (se obtiene una vez y se cachea)
_PUBLIC_IP = None
_PUBLIC_IP_LOCK = threading.Lock()

def get_public_ip():
    global _PUBLIC_IP
    with _PUBLIC_IP_LOCK:
        if _PUBLIC_IP is None:
            try:
                r = requests.get("https://api.ipify.org", timeout=5)
                _PUBLIC_IP = r.text.strip()
            except Exception:
                try:
                    r = requests.get("https://ifconfig.me/ip", timeout=5)
                    _PUBLIC_IP = r.text.strip()
                except Exception:
                    _PUBLIC_IP = "desconocida"
        return _PUBLIC_IP



# =========================
# DB HELPERS
# =========================

def get_connection():
    p = get_conn_params()
    return pytds.connect(
        server=p["server"],
        database=p["database"],
        user=p["user"],
        password=p["password"],
        port=p["port"],
        login_timeout=p["login_timeout"],
        cafile=p.get("cafile"),
        validate_host=p.get("validate_host", False),
    )


_MACHINES_CACHE = {"data": None, "ts": 0.0}
_MACHINES_CACHE_TTL = 300  # refrescar de BD cada 5 min; usar caché si la BD falla
_MACHINES_CACHE_LOCK = threading.Lock()


def get_machines_from_db():
    now_ts = time.time()
    with _MACHINES_CACHE_LOCK:
        cached = _MACHINES_CACHE["data"]
        if cached and (now_ts - _MACHINES_CACHE["ts"]) < _MACHINES_CACHE_TTL:
            return cached

    last_err = None
    for intento in range(3):
        try:
            conn = get_connection()
            try:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT idMaquina, ip, nombre, velocidadMax
                    FROM Administracion.Maquinas
                    WHERE ip IS NOT NULL
                      AND ip != '192.168.250.12'
                      AND tipo = 0
                """)
                machines = [
                    {
                        "id": int(row[0]),
                        "ip": row[1],
                        "nombre": row[2],
                        "velocidadMax": float(row[3]) if row[3] is not None else 0.0
                    }
                    for row in cursor.fetchall()
                ]
            finally:
                conn.close()
            if machines:
                with _MACHINES_CACHE_LOCK:
                    _MACHINES_CACHE["data"] = machines
                    _MACHINES_CACHE["ts"] = now_ts
                return machines
            # Resultado vacío inesperado: preferir la última lista conocida
            with _MACHINES_CACHE_LOCK:
                cached = _MACHINES_CACHE["data"]
            if cached:
                log.warning("get_machines_from_db: BD regresó lista vacía, usando caché")
                return cached
            return machines
        except Exception as e:
            last_err = e
            time.sleep(1.0 * (intento + 1))

    # BD no disponible: usar la última lista conocida aunque esté vencida
    with _MACHINES_CACHE_LOCK:
        cached = _MACHINES_CACHE["data"]
    if cached:
        log.warning("get_machines_from_db: BD no disponible, usando caché (%s)", last_err)
        return cached
    raise last_err




# =========================
# SNAPSHOT SQL (1 query / ciclo)
# =========================

SNAPSHOT_SQL = r"""
DECLARE @dia INT = (DATEPART(WEEKDAY, GETDATE()) + @@DATEFIRST - 2) % 7 + 1;

WITH BaseMaquinas AS (
    SELECT
        M.idMaquina,
        M.ip,
        M.nombre,
        CAST(ISNULL(M.velocidadMax, 0) AS float) AS velocidadMax,
        CAST(ISNULL(M.piezasPorMin, 0) AS float) AS piezasPorMin
    FROM Administracion.Maquinas M
    WHERE M.ip IS NOT NULL
      AND M.ip <> '192.168.250.12'
      AND M.tipo = 0
),
TurnoActivo AS (
    SELECT
        BM.idMaquina,
        HT.idTurno,
        HT.idTM
    FROM BaseMaquinas BM
    LEFT JOIN Produccion.HistorialTurnos HT
        ON HT.idMaquina = BM.idMaquina
       AND HT.fechaFin IS NULL
),
AgregadoTurno AS (
    SELECT
        TA.idMaquina,

        ISNULL(SUM(HC.cantidadFabricado), 0) AS totalFabricado,
        ISNULL(SUM(HC.cantidadMerma), 0) AS totalMerma,

        ISNULL(SUM(DATEDIFF(SECOND, 0, HC.tiempoMuerto)), 0) AS totalMuertoSeg,
        ISNULL(SUM(DATEDIFF(SECOND, 0, HC.tiempoProduccion)), 0) AS totalProduccionSeg,

        MIN(HC.fechaInicio) AS horaInicioMin,

        COUNT(HC.idCorrida) AS cambios,

        CAST(
            SUM(CAST(DATEDIFF(SECOND, 0, HC.tiempoProduccion) AS float) * HC.pzaGolpe)
            / NULLIF(SUM(CAST(DATEDIFF(SECOND, 0, HC.tiempoProduccion) AS float)), 0)
        AS float) AS pzaGolpeProm
    FROM TurnoActivo TA
    LEFT JOIN Produccion.HistorialCorridas HC
        ON HC.idHTurno = TA.idTurno
    GROUP BY TA.idMaquina
)

SELECT
    BM.idMaquina,
    BM.ip,
    BM.nombre,
    BM.velocidadMax,
    BM.piezasPorMin,

    CAST(ISNULL(SL.horasTurno, 0) AS float) AS horasTurno,

    ISNULL(ATu.totalFabricado, 0) AS totalFabricado,
    ISNULL(ATu.totalMerma, 0) AS totalMerma,
    ISNULL(ATu.totalMuertoSeg, 0) AS totalMuertoSeg,
    ISNULL(ATu.totalProduccionSeg, 0) AS totalProduccionSeg,
    ATu.horaInicioMin AS horaInicio,
    ISNULL(ATu.cambios, 0) AS cambios,
    ISNULL(ATu.pzaGolpeProm, 1) AS pzaGolpeProm,

    COALESCE(PxM.nombreParo, 'Corriendo') AS paroActivo,

    ISNULL(CA.idCorridaActual, 0) AS idCorridaActual,
    ISNULL(CA.idTrabajoActual, 0) AS idTrabajoActual,
    ISNULL(CA.idOperacionActual, '') AS idOperacionActual,
    ISNULL(CA.partActual, '') AS partActual,
    CA.corridaInicioActual AS corridaInicioActual,

    ISNULL(CA.cantidadPedido, 0) AS cantidadPedido,
    ISNULL(CA.corridaFabricado, 0) AS corridaFabricado,

    ISNULL(MPA.microparosActual, 0) AS microparosActual,
    ISNULL(MPA.tiempoMicroparosActualSeg, 0) AS tiempoMicroparosActualSeg,

    ISNULL(CT.totalComidaTurnoSeg, 0) AS totalComidaTurnoSeg,
    ISNULL(CC.comidaCorridaSeg, 0) AS comidaCorridaSeg,
    ISNULL(CB.cambiosBonificadoSeg, 0) AS cambiosBonificadoSeg,
    ISNULL(CAS.cambioCorridaSeg,       0) AS cambioCorridaSeg,
    ISNULL(CAS.ajusteCorridaSeg,       0) AS ajusteCorridaSeg,
    ISNULL(CAS.cambioAjusteCorridaSeg, 0) AS cambioAjusteCorridaSeg,

    ISNULL(DG.velocidadMaquina, 0) AS velocidadMaquina,
    ISNULL(CA.pzaGolpeCorridaActual, 1) AS pzaGolpeCorridaActual

FROM BaseMaquinas BM
LEFT JOIN TurnoActivo TA ON TA.idMaquina = BM.idMaquina
LEFT JOIN AgregadoTurno ATu ON ATu.idMaquina = BM.idMaquina

LEFT JOIN Produccion.TiemposMuertos TM ON TA.idTM = TM.idTM
LEFT JOIN Administracion.ParosXMaquina PxM ON TM.idParoXMaquina = PxM.id

LEFT JOIN Administracion.SemanaLaboral SL
    ON SL.idMaquina = BM.idMaquina
   AND SL.dia = @dia

OUTER APPLY (
    SELECT TOP 1
        HC.idCorrida AS idCorridaActual,
        HC.idTrabajo AS idTrabajoActual,
        HC.idOperacion AS idOperacionActual,
        HC.fechaInicio AS corridaInicioActual,
        HC.cantidadPedido,
        HC.cantidadFabricado AS corridaFabricado,
        HC.pzaGolpe AS pzaGolpeCorridaActual,
        T.part AS partActual
    FROM Produccion.HistorialCorridas HC
    LEFT JOIN Produccion.Trabajos T
        ON HC.idTrabajo = T.idTrabajo
    WHERE HC.idHTurno = TA.idTurno
      AND HC.fechaFin IS NULL
      AND HC.fechaInicio >= DATEADD(DAY, -3, GETDATE())
    ORDER BY HC.idCorrida DESC
) CA

OUTER APPLY (
    SELECT
        COUNT(*) AS microparosActual,
        ISNULL(SUM(q.seg), 0) AS tiempoMicroparosActualSeg
    FROM (
        SELECT CASE WHEN TM.idTM = TA.idTM AND TM.FechaInicio IS NOT NULL
            THEN DATEDIFF(SECOND, TM.FechaInicio, CAST(SYSDATETIMEOFFSET() AT TIME ZONE 'Central Standard Time (Mexico)' AS DATETIME))
            ELSE DATEDIFF(SECOND, 0, ISNULL(TM.tiempoMuerto, '00:00:00')) END AS seg
        FROM Produccion.TiemposMuertos TM
        INNER JOIN Administracion.ParosXMaquina PxM
            ON TM.idParoXMaquina = PxM.id
        WHERE TM.idCorrida = CA.idCorridaActual
          AND PxM.nombreParo = 'Producción'
    ) q
    WHERE q.seg < 300
) MPA

-- Tiempo de comida del turno completo (para descontarlo del tiempo muerto)
OUTER APPLY (
    SELECT
        ISNULL(SUM(DATEDIFF(SECOND, 0, ISNULL(TM2.tiempoMuerto, '00:00:00'))), 0) AS totalComidaTurnoSeg
    FROM Produccion.HistorialCorridas HC2
    INNER JOIN Produccion.TiemposMuertos TM2 ON TM2.idCorrida = HC2.idCorrida
    INNER JOIN Administracion.ParosXMaquina PxM2 ON TM2.idParoXMaquina = PxM2.id
    WHERE HC2.idHTurno = TA.idTurno
      AND LOWER(PxM2.nombreParo) = 'comida'
) CT

-- Tiempo de comida de la corrida activa (para ajustar el promedio de velocidad)
OUTER APPLY (
    SELECT
        ISNULL(SUM(q3.seg), 0) AS comidaCorridaSeg
    FROM (
        SELECT CASE WHEN TM3.idTM = TA.idTM AND TM3.FechaInicio IS NOT NULL
            THEN DATEDIFF(SECOND, TM3.FechaInicio, CAST(SYSDATETIMEOFFSET() AT TIME ZONE 'Central Standard Time (Mexico)' AS DATETIME))
            ELSE DATEDIFF(SECOND, 0, ISNULL(TM3.tiempoMuerto, '00:00:00')) END AS seg
        FROM Produccion.TiemposMuertos TM3
        INNER JOIN Administracion.ParosXMaquina PxM3 ON TM3.idParoXMaquina = PxM3.id
        WHERE TM3.idCorrida = CA.idCorridaActual
          AND LOWER(PxM3.nombreParo) = 'comida'
    ) q3
) CC

-- Tiempo bonificado por Cambio de modelo: tope de 16 min (960 seg) por corrida, sumado en todo el turno
OUTER APPLY (
    SELECT
        ISNULL(SUM(seg_cap), 0) AS cambiosBonificadoSeg
    FROM (
        SELECT
            IIF(
                ISNULL(SUM(DATEDIFF(SECOND, 0, ISNULL(TM4.tiempoMuerto, '00:00:00'))), 0) > 960,
                960,
                ISNULL(SUM(DATEDIFF(SECOND, 0, ISNULL(TM4.tiempoMuerto, '00:00:00'))), 0)
            ) AS seg_cap
        FROM Produccion.HistorialCorridas HC4
        INNER JOIN Produccion.TiemposMuertos TM4 ON TM4.idCorrida = HC4.idCorrida
        INNER JOIN Administracion.ParosXMaquina PxM4 ON TM4.idParoXMaquina = PxM4.id
        WHERE HC4.idHTurno = TA.idTurno
          AND PxM4.nombreParo = 'Cambio de modelo'
        GROUP BY HC4.idCorrida
    ) sub
) CB

-- Tiempo de cambio de modelo + ajuste de la corrida activa (para velocidad neta actual)
OUTER APPLY (
    SELECT
        ISNULL(SUM(CASE WHEN q5.nombreParo = 'Cambio de modelo' THEN q5.seg ELSE 0 END), 0) AS cambioCorridaSeg,
        ISNULL(SUM(CASE WHEN q5.nombreParo = 'Ajuste' THEN q5.seg ELSE 0 END), 0) AS ajusteCorridaSeg,
        ISNULL(SUM(q5.seg), 0) AS cambioAjusteCorridaSeg
    FROM (
        SELECT
            PxM5.nombreParo,
            DATEDIFF(SECOND, 0, ISNULL(TM5.tiempoMuerto, '00:00:00')) AS seg
        FROM Produccion.TiemposMuertos TM5
        INNER JOIN Administracion.ParosXMaquina PxM5 ON TM5.idParoXMaquina = PxM5.id
        WHERE TM5.idCorrida = CA.idCorridaActual
          AND PxM5.nombreParo IN ('Cambio de modelo', 'Ajuste')
          AND NOT (TM5.idTM = TA.idTM AND TM5.FechaFin = TM5.FechaInicio)
    ) q5
) CAS

-- Velocidad cruda reportada por la máquina (último registro DatosGrafica del turno)
OUTER APPLY (
    SELECT TOP 1
        CAST(dg2.velocidad AS FLOAT) AS velocidadMaquina
    FROM Produccion.DatosGrafica dg2
    WHERE dg2.idHTurno = TA.idTurno
    ORDER BY dg2.idGrafica DESC
) DG

ORDER BY BM.nombre;
"""

DOWNTIME_DESGLOSE_SQL = r"""
SELECT
    M.idMaquina,
    PxM.nombreParo,
    SUM(DATEDIFF(SECOND, 0, ISNULL(TM.tiempoMuerto, '00:00:00'))) AS seg
FROM Administracion.Maquinas M
INNER JOIN Produccion.HistorialTurnos HT
    ON HT.idMaquina = M.idMaquina AND HT.fechaFin IS NULL
INNER JOIN Produccion.HistorialCorridas HC
    ON HC.idHTurno = HT.idTurno
INNER JOIN Produccion.TiemposMuertos TM
    ON TM.idCorrida = HC.idCorrida
INNER JOIN Administracion.ParosXMaquina PxM
    ON TM.idParoXMaquina = PxM.id
WHERE M.ip IS NOT NULL
  AND M.ip <> '192.168.250.12'
  AND M.tipo = 0
  AND DATEDIFF(SECOND, 0, ISNULL(TM.tiempoMuerto, '00:00:00')) > 0
  AND LOWER(PxM.nombreParo) <> 'comida'
GROUP BY M.idMaquina, PxM.nombreParo
ORDER BY M.idMaquina, seg DESC
"""

PAROS_10MIN_SQL = r"""
WITH TurnoActivo AS (
    SELECT HT.idTurno, HT.idTM
    FROM Produccion.HistorialTurnos HT
    WHERE HT.idMaquina = %s AND HT.fechaFin IS NULL
),
ParosRecientes AS (
    SELECT
        PxM.nombreParo,
        CASE
            WHEN TM.idTM = TA.idTM AND TM.FechaInicio IS NOT NULL
            THEN DATEDIFF(SECOND, TM.FechaInicio, CAST(SYSDATETIMEOFFSET() AT TIME ZONE 'Central Standard Time (Mexico)' AS DATETIME))
            ELSE DATEDIFF(SECOND, 0, ISNULL(TM.tiempoMuerto, '00:00:00'))
        END AS seg
    FROM TurnoActivo TA
    INNER JOIN Produccion.HistorialCorridas HC ON HC.idHTurno = TA.idTurno
    INNER JOIN Produccion.TiemposMuertos TM ON TM.idCorrida = HC.idCorrida
    INNER JOIN Administracion.ParosXMaquina PxM ON TM.idParoXMaquina = PxM.id
    WHERE TM.FechaInicio >= DATEADD(MINUTE, -10, CAST(SYSDATETIMEOFFSET() AT TIME ZONE 'Central Standard Time (Mexico)' AS DATETIME))
      AND LOWER(PxM.nombreParo) NOT IN ('comida', 'cambio de modelo', 'ajuste')
)
SELECT
    COUNT(*) AS n_paros,
    ISNULL(SUM(seg), 0) AS seg_perdidos,
    SUM(CASE WHEN LOWER(nombreParo) LIKE N'producci%%' AND seg < 300 THEN 1 ELSE 0 END) AS n_microparos
FROM ParosRecientes
WHERE seg > 0
"""

TARGET_SPEED_SQL = r"""
WITH TurnoActivo AS (
    SELECT
        HT.idTurno,
        HT.idMaquina
    FROM Produccion.HistorialTurnos HT
    WHERE HT.fechaFin IS NULL
),

CorridaActual AS (
    SELECT
        HC.idCorrida,
        HC.idTrabajo,
        HC.idOperacion,
        HC.fechaInicio,
        HC.idHTurno,
        HC.pzaGolpe,
        M.idMaquina,
        M.nombre AS nombreMaquina,
        CAST(ISNULL(M.velocidadMax, 0) AS float) AS velocidadMax
    FROM Produccion.HistorialCorridas HC
    INNER JOIN TurnoActivo TA
        ON HC.idHTurno = TA.idTurno
    INNER JOIN Administracion.Maquinas M
        ON TA.idMaquina = M.idMaquina
    WHERE HC.fechaFin IS NULL
      AND HC.fechaInicio >= DATEADD(DAY, -3, GETDATE())
),

ActualConParte AS (
    SELECT
        CA.idCorrida,
        CA.idTrabajo,
        CA.idOperacion,
        CA.fechaInicio,
        CA.idHTurno,
        CA.idMaquina,
        CA.nombreMaquina,
        CA.velocidadMax,
        CA.pzaGolpe,
        T.part,
        CASE
            WHEN CA.idOperacion IS NOT NULL AND CHARINDEX('-', CA.idOperacion) > 0
                THEN RIGHT(CA.idOperacion, CHARINDEX('-', REVERSE(CA.idOperacion)) - 1)
            ELSE CA.idOperacion
        END AS operacionBase
    FROM CorridaActual CA
    INNER JOIN Produccion.Trabajos T
        ON CA.idTrabajo = T.idTrabajo
),

HistoricoValido AS (
    SELECT
        A.idCorrida AS idCorridaActual,
        A.idTrabajo AS idTrabajoActual,
        A.idMaquina,
        A.nombreMaquina,
        A.part,
        A.idOperacion,
        A.operacionBase,
        A.velocidadMax,
        A.pzaGolpe,
        HC.idCorrida AS idCorridaHistorica,
        CAST(
            (HC.cantidadFabricado * 3600.0) /
            NULLIF(DATEDIFF(SECOND, HC.fechaInicio, HC.fechaFin), 0)
        AS decimal(18,2)) AS velProm
    FROM ActualConParte A
    INNER JOIN Produccion.HistorialCorridas HC
        ON HC.idTrabajo IN (
            SELECT T2.idTrabajo
            FROM Produccion.Trabajos T2
            WHERE T2.part = A.part
        )
    INNER JOIN Administracion.TurnosXMaquina TxM
        ON HC.idTurnoXMaquina = TxM.id
       AND TxM.idMaquina = A.idMaquina
    WHERE HC.fechaFin IS NOT NULL
      AND HC.idCorrida <> A.idCorrida
      AND (
            CASE
                WHEN HC.idOperacion IS NOT NULL AND CHARINDEX('-', HC.idOperacion) > 0
                    THEN RIGHT(HC.idOperacion, CHARINDEX('-', REVERSE(HC.idOperacion)) - 1)
                ELSE HC.idOperacion
            END
          ) = A.operacionBase
      AND HC.cantidadFabricado >= (HC.cantidadPedido * 0.30)
      AND DATEDIFF(MINUTE, HC.fechaInicio, HC.fechaFin) >= 10
      AND DATEDIFF(SECOND, HC.fechaInicio, HC.fechaFin) > 0
),

Stats AS (
    SELECT
        idCorridaActual,
        idTrabajoActual,
        idMaquina,
        nombreMaquina,
        part,
        idOperacion,
        operacionBase,
        velocidadMax,

        COUNT(velProm) OVER (
            PARTITION BY idCorridaActual, idMaquina, part, operacionBase
        ) AS muestras,

        AVG(velProm) OVER (
            PARTITION BY idCorridaActual, idMaquina, part, operacionBase
        ) AS promedio,

        PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY velProm) OVER (
            PARTITION BY idCorridaActual, idMaquina, part, operacionBase
        ) AS p50,

        PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY velProm) OVER (
            PARTITION BY idCorridaActual, idMaquina, part, operacionBase
        ) AS p75,

        PERCENTILE_CONT(0.80) WITHIN GROUP (ORDER BY velProm) OVER (
            PARTITION BY idCorridaActual, idMaquina, part, operacionBase
        ) AS p80,

        PERCENTILE_CONT(0.90) WITHIN GROUP (ORDER BY velProm) OVER (
            PARTITION BY idCorridaActual, idMaquina, part, operacionBase
        ) AS p90

    FROM HistoricoValido
)

SELECT DISTINCT
    idMaquina,
    nombreMaquina,
    idCorridaActual,
    idTrabajoActual,
    part,
    idOperacion,
    operacionBase,
    muestras,
    CAST(ISNULL(promedio, 0) AS decimal(18,2)) AS promedio,
    CAST(ISNULL(p50, 0) AS decimal(18,2)) AS p50,
    CAST(ISNULL(p75, 0) AS decimal(18,2)) AS p75,
    CAST(ISNULL(p80, 0) AS decimal(18,2)) AS p80,
    CAST(ISNULL(p90, 0) AS decimal(18,2)) AS p90,
    CAST(velocidadMax AS decimal(18,2)) AS velocidadMax,

    CAST(
        CASE
        WHEN muestras >= 10 THEN
            CASE WHEN p90 > (velocidadMax * ISNULL(pzaGolpe, 1))
                THEN (velocidadMax * ISNULL(pzaGolpe, 1))
                ELSE p90 END

        WHEN muestras >= 5 THEN
            CASE WHEN p80 > (velocidadMax * ISNULL(pzaGolpe, 1))
                THEN (velocidadMax * ISNULL(pzaGolpe, 1))
                ELSE p80 END

        WHEN muestras >= 3 THEN
            CASE WHEN p75 > (velocidadMax * ISNULL(pzaGolpe, 1))
                THEN (velocidadMax * ISNULL(pzaGolpe, 1))
                ELSE p75 END

        WHEN muestras >= 1 THEN
            CASE WHEN promedio > (velocidadMax * ISNULL(pzaGolpe, 1))
                THEN (velocidadMax * ISNULL(pzaGolpe, 1))
                ELSE promedio END

        ELSE ((velocidadMax * ISNULL(pzaGolpe, 1)) * 0.80)
    END
    AS int) AS velocidadObjetivo,

    CASE
        WHEN muestras >= 10 THEN 'P90_TOP20'
        WHEN muestras >= 5 THEN 'P80_TOP20'
        WHEN muestras >= 3 THEN 'P75_TOP20'
        WHEN muestras >= 1 THEN 'PROMEDIO_TOP20'
        ELSE 'FALLBACK_80_VELMAX'
    END AS criterioObjetivo

FROM Stats
ORDER BY idMaquina;
"""

TARGET_SPEED_SQL_ONE = r"""
WITH TurnoActivo AS (
    SELECT
        HT.idTurno,
        HT.idMaquina
    FROM Produccion.HistorialTurnos HT
    WHERE HT.fechaFin IS NULL
),

CorridaActual AS (
    SELECT
        HC.idCorrida,
        HC.idTrabajo,
        HC.idOperacion,
        HC.fechaInicio,
        HC.idHTurno,
        HC.pzaGolpe,
        M.idMaquina,
        M.nombre AS nombreMaquina,
        CAST(ISNULL(M.velocidadMax, 0) AS float) AS velocidadMax
    FROM Produccion.HistorialCorridas HC
    INNER JOIN TurnoActivo TA
        ON HC.idHTurno = TA.idTurno
    INNER JOIN Administracion.Maquinas M
        ON TA.idMaquina = M.idMaquina
    WHERE HC.fechaFin IS NULL
      AND HC.fechaInicio >= DATEADD(DAY, -3, GETDATE())
      AND M.idMaquina = %s
),

ActualConParte AS (
    SELECT
        CA.idCorrida,
        CA.idTrabajo,
        CA.idOperacion,
        CA.fechaInicio,
        CA.idHTurno,
        CA.idMaquina,
        CA.nombreMaquina,
        CA.velocidadMax,
        CA.pzaGolpe,
        T.part,
        CASE
            WHEN CA.idOperacion IS NOT NULL AND CHARINDEX('-', CA.idOperacion) > 0
                THEN RIGHT(CA.idOperacion, CHARINDEX('-', REVERSE(CA.idOperacion)) - 1)
            ELSE CA.idOperacion
        END AS operacionBase
    FROM CorridaActual CA
    INNER JOIN Produccion.Trabajos T
        ON CA.idTrabajo = T.idTrabajo
),

HistoricoBase AS (
    SELECT
        A.idCorrida AS idCorridaActual,
        A.idTrabajo AS idTrabajoActual,
        A.idMaquina,
        A.nombreMaquina,
        A.part,
        A.idOperacion,
        A.operacionBase,
        A.velocidadMax,
        A.pzaGolpe,
        HC.idCorrida AS idCorridaHistorica,
        CAST(
            (HC.cantidadFabricado * 3600.0) /
            NULLIF(DATEDIFF(SECOND, HC.fechaInicio, HC.fechaFin), 0)
        AS decimal(18,2)) AS velProm,
        ROW_NUMBER() OVER (
            PARTITION BY A.idCorrida, A.idMaquina, A.part, A.operacionBase
            ORDER BY
                CAST(
                    (HC.cantidadFabricado * 3600.0) /
                    NULLIF(DATEDIFF(SECOND, HC.fechaInicio, HC.fechaFin), 0)
                AS decimal(18,2)) DESC
        ) AS rn
    FROM ActualConParte A
    INNER JOIN Produccion.HistorialCorridas HC
        ON HC.idTrabajo IN (
            SELECT T2.idTrabajo
            FROM Produccion.Trabajos T2
            WHERE T2.part = A.part
        )
    INNER JOIN Administracion.TurnosXMaquina TxM
        ON HC.idTurnoXMaquina = TxM.id
       AND TxM.idMaquina = A.idMaquina
    WHERE HC.fechaFin IS NOT NULL
      AND HC.idCorrida <> A.idCorrida
      AND (
            CASE
                WHEN HC.idOperacion IS NOT NULL AND CHARINDEX('-', HC.idOperacion) > 0
                    THEN RIGHT(HC.idOperacion, CHARINDEX('-', REVERSE(HC.idOperacion)) - 1)
                ELSE HC.idOperacion
            END
          ) = A.operacionBase
      AND HC.cantidadFabricado >= (HC.cantidadPedido * 0.30)
      AND DATEDIFF(MINUTE, HC.fechaInicio, HC.fechaFin) >= 10
      AND DATEDIFF(SECOND, HC.fechaInicio, HC.fechaFin) > 0
),

HistoricoTop20 AS (
    SELECT *
    FROM HistoricoBase
    WHERE rn <= 20
),

Stats AS (
    SELECT
        idCorridaActual,
        idTrabajoActual,
        idMaquina,
        nombreMaquina,
        part,
        idOperacion,
        operacionBase,
        velocidadMax,
        pzaGolpe,

        COUNT(velProm) OVER (
            PARTITION BY idCorridaActual, idMaquina, part, operacionBase
        ) AS muestras,

        AVG(velProm) OVER (
            PARTITION BY idCorridaActual, idMaquina, part, operacionBase
        ) AS promedio,

        PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY velProm) OVER (
            PARTITION BY idCorridaActual, idMaquina, part, operacionBase
        ) AS p50,

        PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY velProm) OVER (
            PARTITION BY idCorridaActual, idMaquina, part, operacionBase
        ) AS p75,

        PERCENTILE_CONT(0.80) WITHIN GROUP (ORDER BY velProm) OVER (
            PARTITION BY idCorridaActual, idMaquina, part, operacionBase
        ) AS p80,

        PERCENTILE_CONT(0.90) WITHIN GROUP (ORDER BY velProm) OVER (
            PARTITION BY idCorridaActual, idMaquina, part, operacionBase
        ) AS p90
    FROM HistoricoTop20
)

SELECT DISTINCT
    idMaquina,
    nombreMaquina,
    idCorridaActual,
    idTrabajoActual,
    part,
    idOperacion,
    operacionBase,
    muestras,
    CAST(ISNULL(promedio, 0) AS decimal(18,2)) AS promedio,
    CAST(ISNULL(p50, 0) AS decimal(18,2)) AS p50,
    CAST(ISNULL(p75, 0) AS decimal(18,2)) AS p75,
    CAST(ISNULL(p80, 0) AS decimal(18,2)) AS p80,
    CAST(ISNULL(p90, 0) AS decimal(18,2)) AS p90,
    CAST(velocidadMax AS decimal(18,2)) AS velocidadMax,

    CAST(
        CASE
            WHEN muestras >= 10 THEN
                CASE WHEN p90 > (velocidadMax * ISNULL(pzaGolpe, 1))
                    THEN (velocidadMax * ISNULL(pzaGolpe, 1))
                    ELSE p90 END

            WHEN muestras >= 5 THEN
                CASE WHEN p80 > (velocidadMax * ISNULL(pzaGolpe, 1))
                    THEN (velocidadMax * ISNULL(pzaGolpe, 1))
                    ELSE p80 END

            WHEN muestras >= 3 THEN
                CASE WHEN p75 > (velocidadMax * ISNULL(pzaGolpe, 1))
                    THEN (velocidadMax * ISNULL(pzaGolpe, 1))
                    ELSE p75 END

            WHEN muestras >= 1 THEN
                CASE WHEN promedio > (velocidadMax * ISNULL(pzaGolpe, 1))
                    THEN (velocidadMax * ISNULL(pzaGolpe, 1))
                    ELSE promedio END

            ELSE ((velocidadMax * ISNULL(pzaGolpe, 1)) * 0.80)
        END
    AS int) AS velocidadObjetivo,

    CASE
        WHEN muestras >= 10 THEN 'P90_TOP20'
        WHEN muestras >= 5 THEN 'P80_TOP20'
        WHEN muestras >= 3 THEN 'P75_TOP20'
        WHEN muestras >= 1 THEN 'PROMEDIO_TOP20'
        ELSE 'FALLBACK_80_VELMAX'
    END AS criterioObjetivo

FROM Stats;
"""

MICROPAROS_BENCHMARK_SQL_ONE = r"""
WITH TurnoActivo AS (
    SELECT
        HT.idTurno,
        HT.idMaquina
    FROM Produccion.HistorialTurnos HT
    WHERE HT.fechaFin IS NULL
),

CorridaActual AS (
    SELECT
        HC.idCorrida,
        HC.idTrabajo,
        HC.idOperacion,
        HC.fechaInicio,
        HC.idHTurno,
        M.idMaquina,
        M.nombre AS nombreMaquina,
        CAST(ISNULL(M.velocidadMax, 0) AS float) AS velocidadMax
    FROM Produccion.HistorialCorridas HC
    INNER JOIN TurnoActivo TA
        ON HC.idHTurno = TA.idTurno
    INNER JOIN Administracion.Maquinas M
        ON TA.idMaquina = M.idMaquina
    WHERE HC.fechaFin IS NULL
      AND HC.fechaInicio >= DATEADD(DAY, -3, GETDATE())
      AND M.idMaquina = %s
),

ActualConParte AS (
    SELECT
        CA.idCorrida,
        CA.idTrabajo,
        CA.idOperacion,
        CA.fechaInicio,
        CA.idHTurno,
        CA.idMaquina,
        CA.nombreMaquina,
        CA.velocidadMax,
        T.part,
        CASE
            WHEN CA.idOperacion IS NOT NULL AND CHARINDEX('-', CA.idOperacion) > 0
                THEN RIGHT(CA.idOperacion, CHARINDEX('-', REVERSE(CA.idOperacion)) - 1)
            ELSE CA.idOperacion
        END AS operacionBase
    FROM CorridaActual CA
    INNER JOIN Produccion.Trabajos T
        ON CA.idTrabajo = T.idTrabajo
),

HistoricoValido AS (
    SELECT
        A.idCorrida AS idCorridaActual,
        A.idMaquina,
        A.part,
        A.operacionBase,
        A.velocidadMax,
        HC.idCorrida AS idCorridaHistorica,
        CAST(
            (HC.cantidadFabricado * 3600.0) /
            NULLIF(DATEDIFF(SECOND, HC.fechaInicio, HC.fechaFin), 0)
        AS decimal(18,2)) AS velocidadCorrida
    FROM ActualConParte A
    INNER JOIN Produccion.HistorialCorridas HC
        ON HC.idTrabajo IN (
            SELECT T2.idTrabajo
            FROM Produccion.Trabajos T2
            WHERE T2.part = A.part
        )
    INNER JOIN Administracion.TurnosXMaquina TxM
        ON HC.idTurnoXMaquina = TxM.id
       AND TxM.idMaquina = A.idMaquina
    WHERE HC.fechaFin IS NOT NULL
      AND HC.idCorrida <> A.idCorrida
      AND (
            CASE
                WHEN HC.idOperacion IS NOT NULL AND CHARINDEX('-', HC.idOperacion) > 0
                    THEN RIGHT(HC.idOperacion, CHARINDEX('-', REVERSE(HC.idOperacion)) - 1)
                ELSE HC.idOperacion
            END
          ) = A.operacionBase
      AND HC.cantidadFabricado >= (HC.cantidadPedido * 0.30)
      AND DATEDIFF(MINUTE, HC.fechaInicio, HC.fechaFin) >= 10
      AND DATEDIFF(SECOND, HC.fechaInicio, HC.fechaFin) > 0
),

Stats AS (
    SELECT
        HV.*,
        COUNT(velocidadCorrida) OVER (
            PARTITION BY idCorridaActual, idMaquina, part, operacionBase
        ) AS muestras,

        AVG(velocidadCorrida) OVER (
            PARTITION BY idCorridaActual, idMaquina, part, operacionBase
        ) AS promedio,

        PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY velocidadCorrida) OVER (
            PARTITION BY idCorridaActual, idMaquina, part, operacionBase
        ) AS p75,

        PERCENTILE_CONT(0.80) WITHIN GROUP (ORDER BY velocidadCorrida) OVER (
            PARTITION BY idCorridaActual, idMaquina, part, operacionBase
        ) AS p80,

        PERCENTILE_CONT(0.90) WITHIN GROUP (ORDER BY velocidadCorrida) OVER (
            PARTITION BY idCorridaActual, idMaquina, part, operacionBase
        ) AS p90
    FROM HistoricoValido HV
),

ConObjetivo AS (
    SELECT DISTINCT
        idCorridaActual,
        idMaquina,
        part,
        operacionBase,
        idCorridaHistorica,
        velocidadCorrida,
        CAST(
            CASE
                WHEN muestras >= 10 THEN CASE WHEN p90 > velocidadMax THEN velocidadMax ELSE p90 END
                WHEN muestras >= 5 THEN CASE WHEN p80 > velocidadMax THEN velocidadMax ELSE p80 END
                WHEN muestras >= 3 THEN CASE WHEN p75 > velocidadMax THEN velocidadMax ELSE p75 END
                WHEN muestras >= 1 THEN CASE WHEN promedio > velocidadMax THEN velocidadMax ELSE promedio END
                ELSE (velocidadMax * 0.80)
            END
        AS float) AS velocidadObjetivo
    FROM Stats
),

BenchmarkElegido AS (
    SELECT TOP 1
        CO.idCorridaActual,
        CO.idMaquina,
        CO.part,
        CO.operacionBase,
        CO.idCorridaHistorica AS benchmarkCorridaId,
        CO.velocidadObjetivo
    FROM ConObjetivo CO
    ORDER BY
        ABS(CO.velocidadCorrida - CO.velocidadObjetivo) ASC,
        CO.velocidadCorrida DESC,
        CO.idCorridaHistorica DESC
),

MicroparosBenchmark AS (
    SELECT
        BE.benchmarkCorridaId,
        COUNT(*) AS microparosBenchmark,
        SUM(DATEDIFF(SECOND, 0, ISNULL(TM.tiempoMuerto, '00:00:00'))) AS tiempoMicroparosBenchmarkSeg
    FROM BenchmarkElegido BE
    LEFT JOIN Produccion.TiemposMuertos TM
        ON TM.idCorrida = BE.benchmarkCorridaId
    LEFT JOIN Administracion.ParosXMaquina PxM
        ON TM.idParoXMaquina = PxM.id
    WHERE PxM.nombreParo = 'Producción'
      AND DATEDIFF(SECOND, 0, ISNULL(TM.tiempoMuerto, '00:00:00')) < 300
    GROUP BY BE.benchmarkCorridaId
)

SELECT
    A.idCorrida AS idCorridaActual,
    A.idMaquina,
    A.part,
    A.operacionBase,
    ISNULL(BE.benchmarkCorridaId, 0) AS benchmarkCorridaId,
    ISNULL(MB.microparosBenchmark, 0) AS microparosBenchmark,
    ISNULL(MB.tiempoMicroparosBenchmarkSeg, 0) AS tiempoMicroparosBenchmarkSeg
FROM ActualConParte A
LEFT JOIN BenchmarkElegido BE
    ON A.idCorrida = BE.idCorridaActual
LEFT JOIN MicroparosBenchmark MB
    ON BE.benchmarkCorridaId = MB.benchmarkCorridaId;
"""


PART_P75_SQL_ONE = r"""
DECLARE @mid INT = %s;
WITH CorridaActual AS (
    SELECT TOP 1
        HC.idCorrida,
        T.part
    FROM Produccion.HistorialCorridas HC
    JOIN Produccion.HistorialTurnos HT ON HC.idHTurno = HT.idTurno
    JOIN Produccion.Trabajos T ON T.idTrabajo = HC.idTrabajo
    WHERE HT.idMaquina = @mid
      AND HC.fechaFin IS NULL
      AND HC.fechaInicio >= DATEADD(DAY, -3, GETDATE())
    ORDER BY HC.idCorrida DESC
),
Historico10 AS (
    SELECT TOP 10
        HC.idCorrida,
        DATEDIFF(SECOND, HC.fechaInicio, HC.fechaFin) AS seg_elapsed,
        HC.cantidadFabricado
    FROM CorridaActual CA
    JOIN Produccion.HistorialCorridas HC ON HC.idTrabajo IN (
        SELECT T2.idTrabajo FROM Produccion.Trabajos T2 WHERE T2.part = CA.part
    )
    JOIN Administracion.TurnosXMaquina TxM
        ON HC.idTurnoXMaquina = TxM.id AND TxM.idMaquina = @mid
    WHERE HC.fechaFin IS NOT NULL
      AND DATEDIFF(SECOND, HC.fechaInicio, HC.fechaFin) > 0
      AND HC.cantidadFabricado >= HC.cantidadPedido * 0.30
      AND DATEDIFF(MINUTE, HC.fechaInicio, HC.fechaFin) >= 10
    ORDER BY HC.fechaInicio DESC
),
TMAgg AS (
    SELECT
        tm.idCorrida,
        SUM(CASE WHEN p.etiqueta = 'Cambio de modelo'
                 THEN DATEDIFF(SECOND, 0, tm.TiempoMuerto) ELSE 0 END) AS seg_cambio,
        SUM(CASE WHEN p.etiqueta = 'Ajuste'
                 THEN DATEDIFF(SECOND, 0, tm.TiempoMuerto) ELSE 0 END) AS seg_ajuste,
        COUNT(CASE WHEN p.etiqueta IN ('Produccion','Producción')
                      AND DATEDIFF(SECOND, 0, tm.TiempoMuerto) < 300 THEN 1 END) AS num_paros_prod,
        SUM(CASE WHEN p.etiqueta IN ('Produccion','Producción')
                      AND DATEDIFF(SECOND, 0, tm.TiempoMuerto) < 300
                 THEN DATEDIFF(SECOND, 0, tm.TiempoMuerto) ELSE 0 END) AS seg_tm_prod,
        SUM(CASE WHEN LOWER(pxm.nombreParo) = 'comida'
                 THEN DATEDIFF(SECOND, 0, tm.TiempoMuerto) ELSE 0 END) AS seg_comida
    FROM Produccion.TiemposMuertos tm
    JOIN Administracion.ParosXMaquina pxm ON pxm.id = tm.idParoXMaquina
    JOIN Administracion.Paros p ON p.idParo = pxm.idParo
    WHERE tm.idCorrida IN (SELECT idCorrida FROM Historico10)
    GROUP BY tm.idCorrida
)
SELECT
    CA.part,
    h.idCorrida,
    h.seg_elapsed,
    h.cantidadFabricado,
    ISNULL(ta.seg_cambio, 0)                                              AS seg_cambio,
    ISNULL(ta.seg_ajuste, 0)                                              AS seg_ajuste,
    ISNULL(ta.seg_cambio, 0) + ISNULL(ta.seg_ajuste, 0)                  AS seg_cambio_ajuste,
    ISNULL(ta.num_paros_prod, 0)                                          AS num_paros_prod,
    ISNULL(ta.seg_tm_prod, 0)                                             AS seg_tm_prod,
    ISNULL(ta.seg_comida, 0)                                              AS seg_comida
FROM Historico10 h
CROSS JOIN CorridaActual CA
LEFT JOIN TMAgg ta ON ta.idCorrida = h.idCorrida
"""


def _advance_to_resultset(cur):
    """Advance pytds cursor past non-result-set statements (e.g. DECLARE)."""
    while cur.description is None:
        try:
            if not cur.nextset():
                break
        except Exception:
            break


def fetch_snapshot_all():
    """
    Regresa: { idMaquina: {col: val, ...}, ... }
    1 solo query para todas las máquinas
    """
    t0 = time.time()
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(SNAPSHOT_SQL)
        _advance_to_resultset(cur)
        if cur.description is None:
            return {}, round((time.time() - t0) * 1000, 2)
        cols = [c[0] for c in cur.description]
        out = {}
        for row in cur.fetchall():
            d = dict(zip(cols, row))
            mid = int(d["idMaquina"])
            out[mid] = d
        sql_ms = round((time.time() - t0) * 1000, 2)
        return out, sql_ms
    finally:
        conn.close()

def fetch_downtime_desglose_all():
    """Retorna { machine_id: [ {"nombre": str, "seg": int}, ... ] } para el turno activo."""
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(DOWNTIME_DESGLOSE_SQL)
        cols = [c[0] for c in cur.description]
        out = {}
        for row in cur.fetchall():
            d = dict(zip(cols, row))
            mid = int(d["idMaquina"])
            if mid not in out:
                out[mid] = []
            out[mid].append({"nombre": d["nombreParo"], "seg": int(d["seg"] or 0)})
        return out
    except Exception:
        return {}
    finally:
        conn.close()


def fetch_target_speeds():
    """
    Regresa:
    {
        idMaquina: {
            "idCorridaActual": ...,
            "idTrabajoActual": ...,
            "part": ...,
            "idOperacion": ...,
            "operacionBase": ...,
            "muestras": ...,
            "promedio": ...,
            "p50": ...,
            "p75": ...,
            "velocidadMax": ...,
            "velocidadObjetivo": ...,
            "criterioObjetivo": ...
        }
    }
    """
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(TARGET_SPEED_SQL)
        cols = [c[0] for c in cur.description]
        out = {}

        for row in cur.fetchall():
            d = dict(zip(cols, row))
            mid = int(d["idMaquina"])
            out[mid] = {
                "idCorridaActual": int(d["idCorridaActual"]) if d.get("idCorridaActual") is not None else None,
                "idTrabajoActual": str(d["idTrabajoActual"]) if d.get("idTrabajoActual") is not None else "",
                "part": d.get("part"),
                "idOperacion": d.get("idOperacion"),
                "operacionBase": d.get("operacionBase"),
                "muestras": int(d["muestras"]) if d.get("muestras") is not None else 0,
                "promedio": float(d["promedio"]) if d.get("promedio") is not None else 0.0,
                "p50": float(d["p50"]) if d.get("p50") is not None else 0.0,
                "p75": float(d["p75"]) if d.get("p75") is not None else 0.0,
                "velocidadMax": float(d["velocidadMax"]) if d.get("velocidadMax") is not None else 0.0,
                "velocidadObjetivo": int(d["velocidadObjetivo"]) if d.get("velocidadObjetivo") is not None else 0,
                "criterioObjetivo": d.get("criterioObjetivo") or "N/A",
            }
        return out
    finally:
        conn.close()

def fetch_target_speed_for_machine(machine_id: int):
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(TARGET_SPEED_SQL_ONE, (machine_id,))
        cols = [c[0] for c in cur.description]
        row = cur.fetchone()

        if not row:
            return None

        d = dict(zip(cols, row))

        return {
            "idCorridaActual": int(d["idCorridaActual"]) if d.get("idCorridaActual") is not None else None,
            "idTrabajoActual": str(d["idTrabajoActual"]) if d.get("idTrabajoActual") is not None else "",
            "part": d.get("part"),
            "idOperacion": d.get("idOperacion"),
            "operacionBase": d.get("operacionBase"),
            "muestras": int(d["muestras"]) if d.get("muestras") is not None else 0,
            "promedio": float(d["promedio"]) if d.get("promedio") is not None else 0.0,
            "p50": float(d["p50"]) if d.get("p50") is not None else 0.0,
            "p75": float(d["p75"]) if d.get("p75") is not None else 0.0,
            "velocidadMax": float(d["velocidadMax"]) if d.get("velocidadMax") is not None else 0.0,
            "velocidadObjetivo": int(d["velocidadObjetivo"]) if d.get("velocidadObjetivo") is not None else 0,
            "criterioObjetivo": d.get("criterioObjetivo") or "N/A",
        }
    finally:
        conn.close()

def fetch_microparos_benchmark_for_machine(machine_id: int):
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(MICROPAROS_BENCHMARK_SQL_ONE, (machine_id,))
        cols = [c[0] for c in cur.description]
        row = cur.fetchone()

        if not row:
            return None

        d = dict(zip(cols, row))

        return {
            "idCorridaActual": int(d["idCorridaActual"]) if d.get("idCorridaActual") is not None else 0,
            "benchmarkCorridaId": int(d["benchmarkCorridaId"]) if d.get("benchmarkCorridaId") is not None else 0,
            "microparosBenchmark": int(d["microparosBenchmark"]) if d.get("microparosBenchmark") is not None else 0,
            "tiempoMicroparosBenchmarkSeg": int(d["tiempoMicroparosBenchmarkSeg"]) if d.get("tiempoMicroparosBenchmarkSeg") is not None else 0,
            "part": d.get("part"),
            "operacionBase": d.get("operacionBase"),
        }
    finally:
        conn.close()


def fetch_paros_10min(machine_id: int) -> dict:
    """Devuelve n_paros, seg_perdidos y n_microparos en los últimos 10 minutos."""
    try:
        conn = get_connection()
        try:
            cur = conn.cursor()
            cur.execute(PAROS_10MIN_SQL, (machine_id,))
            row = cur.fetchone()
            if row:
                return {
                    "n_paros":      int(row[0] or 0),
                    "seg_perdidos": int(row[1] or 0),
                    "n_microparos": int(row[2] or 0),
                }
        finally:
            conn.close()
    except Exception as e:
        log.warning("fetch_paros_10min(%s) falló: %s", machine_id, e)
    return {"n_paros": 0, "seg_perdidos": 0, "n_microparos": 0}


def _percentile(vals, pct):
    """Interpolated percentile for a list of numeric values."""
    s = sorted(v for v in vals if v is not None)
    if not s:
        return 0.0
    n = len(s)
    i = pct * (n - 1)
    lo = s[int(i)]
    hi = s[min(int(i) + 1, n - 1)]
    return lo + (i - int(i)) * (hi - lo)


def fetch_part_p75_for_machine(machine_id: int):
    """Calcula P75 de velocidad neta, cambio+ajuste y microparos
    usando las últimas 10 corridas de la parte actual en esa máquina."""
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(PART_P75_SQL_ONE, (machine_id,))
        _advance_to_resultset(cur)
        if cur.description is None:
            return None
        cols = [c[0] for c in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        if not rows:
            return None

        part = rows[0].get("part") or ""
        vel_netas, cambio_ajustes, seg_cambios, seg_ajustes = [], [], [], []
        paros_list, seg_tm_prods, paros_por_hora_list = [], [], []

        # Paros/hora de la corrida ANTERIOR (la corrida completada más reciente,
        # es decir la del idCorrida más alto entre las 10 del histórico).
        prev_corrida_id    = -1
        paros_hora_anterior = 0.0

        for r in rows:
            seg_elapsed = int(r.get("seg_elapsed") or 0)
            fab = float(r.get("cantidadFabricado") or 0)
            seg_ca = int(r.get("seg_cambio_ajuste") or 0)
            seg_c  = int(r.get("seg_cambio") or 0)
            seg_a  = int(r.get("seg_ajuste") or 0)
            np_ = int(r.get("num_paros_prod") or 0)
            seg_tp = int(r.get("seg_tm_prod") or 0)
            seg_com = min(int(r.get("seg_comida") or 0), COMIDA_DESCUENTO_MAX_SEG)
            id_corrida = int(r.get("idCorrida") or 0)

            seg_neto = seg_elapsed - seg_ca
            if seg_neto > 60 and fab > 0:
                vel_netas.append(fab * 3600.0 / seg_neto)

            cambio_ajustes.append(seg_ca)
            seg_cambios.append(seg_c)
            seg_ajustes.append(seg_a)
            paros_list.append(np_)
            seg_tm_prods.append(seg_tp)

            # Paros/hora sobre tiempo productivo real:
            # elapsed − comida − cambio+ajuste − tiempo muerto de paros en producción
            seg_productivo = seg_elapsed - seg_com - seg_ca - seg_tp
            if seg_productivo > 60:
                pph = np_ * 3600.0 / seg_productivo
                paros_por_hora_list.append(pph)
                if id_corrida > prev_corrida_id:
                    prev_corrida_id     = id_corrida
                    paros_hora_anterior = round(pph, 2)

        vel_neta_p75       = int(round(_percentile(vel_netas,         0.75))) if vel_netas else 0
        cambio_ajuste_p75  = int(round(_percentile(cambio_ajustes,    0.75))) if cambio_ajustes else 0
        cambio_p75         = int(round(_percentile(seg_cambios,       0.75))) if seg_cambios else 0
        ajuste_p75         = int(round(_percentile(seg_ajustes,       0.75))) if seg_ajustes else 0
        microparos_p75     = int(round(_percentile(paros_list,        0.75))) if paros_list else 0
        seg_tm_prod_p75    = int(round(_percentile(seg_tm_prods,      0.75))) if seg_tm_prods else 0
        paros_hora_p75     = round(_percentile(paros_por_hora_list,   0.75), 2) if paros_por_hora_list else 0.0

        return {
            "part":               part,
            "muestrasP75":        len(rows),
            "velNetaP75":         vel_neta_p75,
            "cambioAjusteP75Seg": cambio_ajuste_p75,
            "cambioP75Seg":       cambio_p75,
            "ajusteP75Seg":       ajuste_p75,
            "microparosP75":      microparos_p75,
            "segTmProdP75":       seg_tm_prod_p75,
            "parosPorHoraP75":    paros_hora_p75,
            "parosPorHoraAnterior": paros_hora_anterior,
        }
    finally:
        conn.close()


def fetch_corrida_duration_sec(corrida_id: int):
    if not corrida_id or corrida_id <= 0:
        return 0

    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT DATEDIFF(SECOND, fechaInicio, fechaFin) AS duracionSeg "
            "FROM Produccion.HistorialCorridas "
            "WHERE idCorrida = %s",
            (corrida_id,)
        )
        row = cur.fetchone()
        if not row or row[0] is None:
            return 0
        duracion = int(row[0])
        return max(0, duracion)
    except Exception:
        return 0
    finally:
        conn.close()


def fetch_corrida_setup_comida_sec(corrida_id: int):
    """Segundos de cambio de modelo + ajuste y de comida de una corrida histórica.
    Devuelve (seg_cambio_ajuste, seg_comida)."""
    if not corrida_id or corrida_id <= 0:
        return 0, 0

    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT
                ISNULL(SUM(CASE WHEN p.etiqueta IN ('Cambio de modelo','Ajuste')
                         THEN DATEDIFF(SECOND, 0, tm.TiempoMuerto) ELSE 0 END), 0) AS seg_ca,
                ISNULL(SUM(CASE WHEN LOWER(pxm.nombreParo) = 'comida'
                         THEN DATEDIFF(SECOND, 0, tm.TiempoMuerto) ELSE 0 END), 0) AS seg_comida
            FROM Produccion.TiemposMuertos tm
            JOIN Administracion.ParosXMaquina pxm ON pxm.id = tm.idParoXMaquina
            JOIN Administracion.Paros p ON p.idParo = pxm.idParo
            WHERE tm.idCorrida = %s
            """,
            (corrida_id,)
        )
        row = cur.fetchone()
        if not row:
            return 0, 0
        return max(0, int(row[0] or 0)), max(0, int(row[1] or 0))
    except Exception:
        return 0, 0
    finally:
        conn.close()

# =========================
# HELPERS (format / time)
# =========================

def seconds_to_hhmmss(sec: int) -> str:
    try:
        sec = int(sec or 0)
    except Exception:
        sec = 0
    sec = max(0, sec)
    h = sec // 3600
    m = (sec % 3600) // 60
    s = sec % 60
    return f"{h:02d}:{m:02d}:{s:02d}"


def normalize_turno_start_dt(hora_inicio, now: datetime) -> datetime | None:
    """
    - si hora_inicio es datetime: regresa tal cual
    - si es time: lo combina con la fecha de hoy y maneja cruce de medianoche
    """
    if hora_inicio is None:
        return None

    if isinstance(hora_inicio, datetime):
        return hora_inicio

    # si viene como time (pyodbc puede regresarlo como datetime.time)
    try:
        hi_time = hora_inicio  # expected: datetime.time
        dt = datetime.combine(now.date(), hi_time)
        # si la horaInicio "está en el futuro" vs ahora, asumimos que empezó ayer (cruce medianoche)
        if dt > now:
            dt = dt - timedelta(days=1)
        return dt
    except Exception:
        return None


# =========================
# OEE (segundos)
# =========================

def calcular_oee_segundos(
    totalFabricado,
    totalMerma,
    muerto_seg,
    produccion_seg,
    velocidad_max,
    piezas_por_golpe=1,
    cambios_bonificado_seg=0
):
    if not totalFabricado or int(totalFabricado) <= 0:
        return {"Disponibilidad": 0, "Rendimiento": 0, "Calidad": 0, "OEE": 0}

    tiempo_muerto = max(0, int(muerto_seg or 0))
    tiempo_prod = max(0, int(produccion_seg or 0))
    tiempo_total = tiempo_muerto + tiempo_prod

    if tiempo_total <= 0 or not velocidad_max or float(velocidad_max) <= 0:
        return {"Disponibilidad": 0, "Rendimiento": 0, "Calidad": 0, "OEE": 0}

    autorizado_seg = min(int(cambios_bonificado_seg or 0), tiempo_muerto)
    tiempo_muerto -= autorizado_seg
    tiempo_prod += autorizado_seg

    disponibilidad = tiempo_prod / tiempo_total

    velocidad_real_hora = float(velocidad_max) * float(piezas_por_golpe or 1)
    if tiempo_prod > 0 and velocidad_real_hora > 0:
        tiempo_ciclo_ideal = 3600 / velocidad_real_hora
        rendimiento = min((tiempo_ciclo_ideal * int(totalFabricado)) / tiempo_prod, 1)
    else:
        rendimiento = 0

    fabricado = int(totalFabricado)
    merma = int(totalMerma or 0)
    calidad = ((fabricado - merma) / fabricado) if fabricado > 0 else 0

    oee = disponibilidad * rendimiento * calidad
    return {
        "Disponibilidad": round(disponibilidad * 100, 2),
        "Rendimiento": round(rendimiento * 100, 2),
        "Calidad": round(calidad * 100, 2),
        "OEE": round(oee * 100, 2),
    }


# =========================
# MAIN MACHINE PREP (NO SQL)
# =========================

def prepare_machine_data(m, now=None, snap_row=None, target_row=None, microbench_row=None, part_p75_row=None, desglose_row=None):
    if now is None:
        now = datetime.now() + MEXICO_UTC_OFFSET

    machine_id = m["id"]

    # 1) Determinar estado desde snapshot SQL
    # Sin snapshot -> sin datos
    if not snap_row:
        return {"id": machine_id, "nombre": m["nombre"], "apagada": True}

    # Una maquina esta corriendo si tiene corrida activa:
    # fechaFin IS NULL y fechaInicio dentro de los ultimos 3 dias (ya filtrado por el SQL).
    id_corrida_activa = int(snap_row.get("idCorridaActual") or 0)
    if id_corrida_activa == 0:
        return {"id": machine_id, "nombre": m["nombre"], "estado": "SIN TRABAJO CARGADO", "apagada": False}

    # Estado viene directamente del SQL (paroActivo = 'Corriendo' o nombre del paro)
    estado = snap_row.get("paroActivo") or "Parada"
    velocidad_piezas_hora = 0  # se asignara tras calcular velocidad_promedio_corrida

    # 4) Datos de turno desde snapshot
    total_fab = int(snap_row.get("totalFabricado") or 0)
    merma = int(snap_row.get("totalMerma") or 0)
    comida_turno_seg = int(snap_row.get("totalComidaTurnoSeg") or 0)
    comida_corrida_seg = int(snap_row.get("comidaCorridaSeg") or 0)
    # Paro de comida: se descuenta el tiempo real pero como máximo 30 min (la comida
    # oficial dura 30 min) para que no penalice velocidades ni desempeño. Si el paro real
    # fue menor se descuenta lo real; si fue mayor, solo se exenta hasta 30 min.
    comida_turno_seg = min(comida_turno_seg, COMIDA_DESCUENTO_MAX_SEG)
    comida_corrida_seg = min(comida_corrida_seg, COMIDA_DESCUENTO_MAX_SEG)
    # Descuenta tiempo de comida del tiempo muerto (no debe penalizar la máquina)
    muerto_seg = max(0, int(snap_row.get("totalMuertoSeg") or 0) - comida_turno_seg)
    prod_seg = int(snap_row.get("totalProduccionSeg") or 0)
    cambios = int(snap_row.get("cambios") or 0)
    pzaGolpe = float(snap_row.get("pzaGolpeProm") or 1)

    hora_inicio = snap_row.get("horaInicio")
    hora_inicio_dt = normalize_turno_start_dt(hora_inicio, now)

    # 5) Avance real (corrida activa)
    pedido = float(snap_row.get("cantidadPedido") or 0)
    corrida_fab = float(snap_row.get("corridaFabricado") or 0)
    avance_real = round((corrida_fab / pedido) * 100, 1) if pedido > 0 else 0
        # 5.1) Velocidad promedio de la corrida actual (incluye todo el tiempo transcurrido)
    velocidad_promedio_corrida = 0

    corrida_inicio = snap_row.get("corridaInicioActual")
    corrida_inicio_dt = None

    if isinstance(corrida_inicio, datetime):
        corrida_inicio_dt = corrida_inicio
    else:
        try:
            # por si viene como string desde pyodbc / SQL
            corrida_inicio_dt = datetime.fromisoformat(str(corrida_inicio))
        except Exception:
            corrida_inicio_dt = None

    cambio_corrida_seg        = int(snap_row.get("cambioCorridaSeg")       or 0)
    ajuste_corrida_seg        = int(snap_row.get("ajusteCorridaSeg")       or 0)
    cambio_ajuste_corrida_seg = int(snap_row.get("cambioAjusteCorridaSeg") or 0)

    if corrida_inicio_dt is not None and corrida_fab > 0:
        seg_corrida = max(0.0, (now - corrida_inicio_dt).total_seconds())
        # Descontar el tiempo de comida de la corrida: no penaliza la velocidad promedio
        seg_corrida = max(1.0, seg_corrida - comida_corrida_seg)
        if seg_corrida > 0:
            velocidad_promedio_corrida = round((corrida_fab * 3600.0) / seg_corrida, 0)

    # Velocidad neta de la corrida: descuenta también cambio+ajuste
    velocidad_neta_corrida = 0
    if corrida_inicio_dt is not None and corrida_fab > 0:
        seg_total_raw = max(0.0, (now - corrida_inicio_dt).total_seconds())
        seg_neto = max(1.0, seg_total_raw - comida_corrida_seg - cambio_ajuste_corrida_seg)
        velocidad_neta_corrida = round((corrida_fab * 3600.0) / seg_neto, 0)

    # Velocidad actual: promedio de la corrida si corriendo, 0 si parada
    velocidad_piezas_hora = velocidad_promedio_corrida if estado == "Corriendo" else 0

    # 6) Avances teóricos
    piezasPorMin = float(snap_row.get("piezasPorMin") or 0)
    horasTurno = float(snap_row.get("horasTurno") or 0)

    avance_teorico = 0
    avance_real_turno = 0
    piezas_teoricas_ahora = 0

    if piezasPorMin > 0 and horasTurno > 0:
        total_teorico_turno = piezasPorMin * horasTurno * 60

        # % real del turno completo
        if total_teorico_turno > 0:
            avance_real_turno = round((total_fab / total_teorico_turno) * 100, 1)

        # % teórico por tiempo transcurrido desde horaInicio
        if hora_inicio_dt is not None and total_teorico_turno > 0:
            minutos = max(0, (now - hora_inicio_dt).total_seconds() / 60.0)
            piezas_teoricas_ahora = piezasPorMin * minutos
            avance_teorico = round(min((piezas_teoricas_ahora / total_teorico_turno) * 100, 100), 1)

    # 7) OEE
    velMax = float(snap_row.get("velocidadMax") or m.get("velocidadMax", 0) or 0)
    pzaGolpeActual = float(snap_row.get("pzaGolpeCorridaActual") or 1)
    velMaxPzas = velMax * pzaGolpeActual   # velocidadMax en Golpes/Hr → Pzas/Hr
    cambios_bonificado_seg = int(snap_row.get("cambiosBonificadoSeg") or 0)
    oee = calcular_oee_segundos(
        totalFabricado=total_fab,
        totalMerma=merma,
        muerto_seg=muerto_seg,
        produccion_seg=prod_seg,
        velocidad_max=velMax,
        piezas_por_golpe=pzaGolpe,
        cambios_bonificado_seg=cambios_bonificado_seg
    )

    # 8) Velocidad objetivo / cumplimiento
    velocidad_objetivo_raw = 0
    criterio_objetivo = "N/A"
    muestras_objetivo = 0
    part_actual = snap_row.get("partActual")
    operacion_base = None

    if target_row:
        velocidad_objetivo_raw = int(target_row.get("velocidadObjetivo") or 0)
        criterio_objetivo = str(target_row.get("criterioObjetivo") or "N/A")
        muestras_objetivo = int(target_row.get("muestras") or 0)

        if target_row.get("part"):
            part_actual = target_row.get("part")

        operacion_base = target_row.get("operacionBase")

    # fallback defensivo extra en Python por si algo raro llega en 0
    if velocidad_objetivo_raw <= 0:
        velocidad_objetivo_raw = int(max(1, velMax * 0.80)) if velMax > 0 else 0
        if criterio_objetivo == "N/A":
            criterio_objetivo = "FALLBACK_80_VELMAX"

    cumplimiento_velocidad = 0.0
    if velocidad_objetivo_raw > 0:
        cumplimiento_velocidad = round((float(velocidad_promedio_corrida) / float(velocidad_objetivo_raw)) * 100, 1)

    # ── P75 de las últimas 10 corridas de la parte actual ─────
    p75 = part_p75_row or {}
    vel_neta_p75          = int(p75.get("velNetaP75")          or 0)
    cambio_ajuste_p75_seg = int(p75.get("cambioAjusteP75Seg")  or 0)
    cambio_p75_seg        = int(p75.get("cambioP75Seg")        or 0)
    ajuste_p75_seg        = int(p75.get("ajusteP75Seg")        or 0)
    microparos_p75        = int(p75.get("microparosP75")        or 0)
    seg_tm_prod_p75       = int(p75.get("segTmProdP75")         or 0)
    paros_por_hora_p75    = float(p75.get("parosPorHoraP75")    or 0.0)
    paros_por_hora_anterior = float(p75.get("parosPorHoraAnterior") or 0.0)
    muestras_p75          = int(p75.get("muestrasP75")          or 0)

    # Cumplimiento neto: velocidad neta actual vs P75 neta histórica
    cumplimiento_neto = 0.0
    if vel_neta_p75 > 0 and velocidad_neta_corrida > 0:
        cumplimiento_neto = round((float(velocidad_neta_corrida) / float(vel_neta_p75)) * 100, 1)
    elif velocidad_objetivo_raw > 0 and velocidad_neta_corrida > 0:
        cumplimiento_neto = round((float(velocidad_neta_corrida) / float(velocidad_objetivo_raw)) * 100, 1)

    # Velocidad necesaria para terminar la corrida superando el P75 en al menos 5%
    vel_necesaria      = 0
    vel_necesaria_fmt  = "--"
    vel_nec_alcanzable = False   # True = verde (lograble), False = rojo (corre al máximo)
    if vel_neta_p75 > 0 and velocidad_neta_corrida > 0 and corrida_fab > 0 and pedido > corrida_fab:
        target_vel               = vel_neta_p75 * 1.05
        piezas_falt              = pedido - corrida_fab
        seg_neto_actual          = (corrida_fab * 3600.0) / velocidad_neta_corrida
        seg_neto_total_permitido = (pedido      * 3600.0) / target_vel
        seg_neto_restante        = seg_neto_total_permitido - seg_neto_actual
        if seg_neto_restante > 0:
            vn = int(round(piezas_falt * 3600.0 / seg_neto_restante))
            if velMaxPzas > 0 and vn > velMaxPzas:
                # Requiere más velocidad de la que la máquina puede dar → no mostrar
                vel_necesaria_fmt = "--"
            else:
                vel_necesaria      = vn
                vel_necesaria_fmt  = f"{vel_necesaria:,}"
                vel_nec_alcanzable = True
        # else: seg_neto_restante ≤ 0 → ya imposible, no mostrar nada (fmt queda "--")

    microparos_actual = int(snap_row.get("microparosActual") or 0)
    tiempo_microparos_actual_seg = int(snap_row.get("tiempoMicroparosActualSeg") or 0)

    microparos_benchmark = 0
    tiempo_microparos_benchmark_seg = 0
    benchmark_corrida_id = 0

    if microbench_row:
        microparos_benchmark = int(microbench_row.get("microparosBenchmark") or 0)
        tiempo_microparos_benchmark_seg = int(microbench_row.get("tiempoMicroparosBenchmarkSeg") or 0)
        benchmark_corrida_id = int(microbench_row.get("benchmarkCorridaId") or 0)

    microparos_restantes = max(0, microparos_benchmark - microparos_actual)
    microparos_delta = microparos_actual - microparos_benchmark

    tiempo_microparos_restante_seg = max(0, tiempo_microparos_benchmark_seg - tiempo_microparos_actual_seg)
    tiempo_microparos_delta_seg = tiempo_microparos_actual_seg - tiempo_microparos_benchmark_seg

    if microparos_benchmark <= 0:
        microparos_estado = "verde" if microparos_actual == 0 else "rojo"
    else:
        ratio_micro = microparos_actual / microparos_benchmark
        if ratio_micro <= 0.7:
            microparos_estado = "verde"
        elif ratio_micro <= 1.0:
            microparos_estado = "amarillo"
        else:
            microparos_estado = "rojo"

    if tiempo_microparos_benchmark_seg <= 0:
        tiempo_microparos_estado = "verde" if tiempo_microparos_actual_seg == 0 else "rojo"
    else:
        ratio_tiempo_micro = tiempo_microparos_actual_seg / tiempo_microparos_benchmark_seg
        if ratio_tiempo_micro <= 0.7:
            tiempo_microparos_estado = "verde"
        elif ratio_tiempo_micro <= 1.0:
            tiempo_microparos_estado = "amarillo"
        else:
            tiempo_microparos_estado = "rojo"

    # 7.1) Cálculo de paros por hora (nuevo)
    paros_por_hora_actual = 0.0
    paros_por_hora_benchmark = 0.0
    try:
        # Tiempo productivo real de la corrida actual:
        # elapsed − comida − cambio+ajuste − tiempo muerto de microparos
        seg_productivo_actual = 0.0
        if corrida_inicio_dt is not None:
            seg_elapsed_actual = max(0.0, (now - corrida_inicio_dt).total_seconds())
            seg_productivo_actual = max(
                0.0,
                seg_elapsed_actual
                - comida_corrida_seg
                - cambio_ajuste_corrida_seg
                - tiempo_microparos_actual_seg,
            )
        if seg_productivo_actual > 60:
            paros_por_hora_actual = round(microparos_actual * 3600.0 / seg_productivo_actual, 2)
        else:
            paros_por_hora_actual = 0.0

        benchmark_corrida_duracion_seg = fetch_corrida_duration_sec(benchmark_corrida_id)
        bench_ca_seg, bench_comida_seg = fetch_corrida_setup_comida_sec(benchmark_corrida_id)
        bench_comida_seg = min(bench_comida_seg, COMIDA_DESCUENTO_MAX_SEG)
        seg_productivo_benchmark = max(
            0.0,
            benchmark_corrida_duracion_seg
            - bench_comida_seg
            - bench_ca_seg
            - tiempo_microparos_benchmark_seg,
        )
        if seg_productivo_benchmark > 60:
            paros_por_hora_benchmark = round(microparos_benchmark * 3600.0 / seg_productivo_benchmark, 2)
        else:
            paros_por_hora_benchmark = 0.0
    except Exception:
        paros_por_hora_actual = 0.0
        paros_por_hora_benchmark = 0.0

    # Formatos
        # tomar ids actuales desde snapshot (disparador real)
    id_corrida_actual_snap = int(snap_row.get("idCorridaActual") or 0)
    id_trabajo_actual_snap = str(snap_row.get("idTrabajoActual") or "")
    id_operacion_actual_snap = str(snap_row.get("idOperacionActual") or "")

    # Formatos
    hora_inicio_str = "00:00:00"
    if hora_inicio_dt is not None:
        hora_inicio_str = hora_inicio_dt.strftime("%H:%M:%S")

    return {
        "id": machine_id,
        "nombre": m["nombre"],

        "cantidad": f"{int(corrida_fab):,}",
        "cantidadTurno": f"{int(total_fab):,}",
        "Trabajos": cambios,
        "horaInicio": hora_inicio_str,
        "tiempoMuerto": seconds_to_hhmmss(muerto_seg),

        "estado": estado,

        "velocidadPiezasPorHora": f"{int(velocidad_piezas_hora):,}",
        "velocidadActualRaw": int(velocidad_piezas_hora),

        "velocidadRolling": int(snap_row.get("_velocidadRolling") or 0),
        "velocidadMaquina": float(snap_row.get("velocidadMaquina") or 0) * float(snap_row.get("pzaGolpeCorridaActual") or 1),

        "velocidadObjetivo": f"{int(velocidad_objetivo_raw):,}",
        "velocidadObjetivoRaw": int(velocidad_objetivo_raw),

        "velocidadPromedioCorrida": f"{int(velocidad_promedio_corrida):,}",
        "velocidadPromedioCorridaRaw": int(velocidad_promedio_corrida),

        "cumplimientoVelocidad": cumplimiento_velocidad,
        "criterioObjetivo": criterio_objetivo,
        "muestrasObjetivo": muestras_objetivo,

        "partActual": part_actual,
        "operacionBase": operacion_base,

        # estos 3 deben venir del snapshot
        "idCorridaActual": id_corrida_actual_snap,
        "idTrabajoActual": id_trabajo_actual_snap,
        "idOperacionActual": id_operacion_actual_snap,

        "avanceReal": avance_real,
        "avanceTeorico": avance_teorico,
        "avanceRealTurno": avance_real_turno,
        "piezasTeoricasAhora": int(piezas_teoricas_ahora),

        "oee": oee["OEE"],
        "disponibilidad": oee["Disponibilidad"],
        "rendimiento": oee["Rendimiento"],
        "calidad": oee["Calidad"],

        "pzaGolpe": pzaGolpe,
        "cantidadPedido": f"{int(pedido):,}",
        "cantidadCorrida": f"{int(corrida_fab):,}",

        "benchmarkCorridaId": benchmark_corrida_id,

        "microparosActual": microparos_actual,
        "microparosBenchmark": microparos_benchmark,
        "microparosRestantes": microparos_restantes,
        "microparosDelta": microparos_delta,
        "microparosEstado": microparos_estado,

        "parosPorHoraActual": paros_por_hora_actual,
        "parosPorHoraBenchmark": paros_por_hora_benchmark,
        "parosPorHoraAnterior": paros_por_hora_anterior,
        "parosPorHoraDelta": round(paros_por_hora_actual - paros_por_hora_anterior, 2),

        "tiempoMicroparosActualSeg": tiempo_microparos_actual_seg,
        "tiempoMicroparosActual": seconds_to_hhmmss(tiempo_microparos_actual_seg),
        "tiempoMicroparosBenchmarkSeg": tiempo_microparos_benchmark_seg,
        "tiempoMicroparosBenchmark": seconds_to_hhmmss(tiempo_microparos_benchmark_seg),
        "tiempoMicroparosRestanteSeg": tiempo_microparos_restante_seg,
        "tiempoMicroparosRestante": seconds_to_hhmmss(tiempo_microparos_restante_seg),
        "tiempoMicroparosDeltaSeg": tiempo_microparos_delta_seg,
        "tiempoMicroparosDelta": seconds_to_hhmmss(abs(tiempo_microparos_delta_seg)),
        "tiempoMicroparosEstado": tiempo_microparos_estado,

        "apagada": False,

        # ── P75 histórico de la parte (últimas 10 corridas) ──
        "velNetaP75":          vel_neta_p75,
        "velNetaP75Fmt":       f"{vel_neta_p75:,}",
        "velNetaCorrida":      int(velocidad_neta_corrida),
        "velNetaCorridaFmt":   f"{int(velocidad_neta_corrida):,}",
        "cumplimientoNeto":    cumplimiento_neto,
        "velNecesaria":           vel_necesaria,
        "velNecesariaFmt":        vel_necesaria_fmt,
        "velNecAlcanzable":       vel_nec_alcanzable,
        "velocidadMaxRaw":        int(velMaxPzas),
        "cambioCorridaSeg":    cambio_corrida_seg,
        "cambioCorridaFmt":    seconds_to_hhmmss(cambio_corrida_seg),
        "ajusteCorridaSeg":    ajuste_corrida_seg,
        "ajusteCorridaFmt":    seconds_to_hhmmss(ajuste_corrida_seg),
        "cambioP75Seg":        cambio_p75_seg,
        "cambioP75Fmt":        seconds_to_hhmmss(cambio_p75_seg),
        "ajusteP75Seg":        ajuste_p75_seg,
        "ajusteP75Fmt":        seconds_to_hhmmss(ajuste_p75_seg),
        "cambioAjusteCorridaSeg": cambio_ajuste_corrida_seg,
        "cambioAjusteCorrida": seconds_to_hhmmss(cambio_ajuste_corrida_seg),
        "cambioAjusteP75Seg":  cambio_ajuste_p75_seg,
        "cambioAjusteP75":     seconds_to_hhmmss(cambio_ajuste_p75_seg),
        "microparosP75":       microparos_p75,
        "parosPorHoraP75":     paros_por_hora_p75,
        "segTmProdP75":        seg_tm_prod_p75,
        "tiempoTmProdP75":     seconds_to_hhmmss(seg_tm_prod_p75),
        "muestrasP75":         muestras_p75,
        "parosDesglose":       desglose_row or [],

        # ── Estabilidad Máquina (últimos 10 min) ──
        **_compute_estabilidad(
            mid=machine_id,
            vel_raw=int(float(snap_row.get("velocidadMaquina") or 0) * float(snap_row.get("pzaGolpeCorridaActual") or 1)),
            **fetch_paros_10min(machine_id),
            ts=time.time(),
        ),
    }


def build_mini_from_machine_data(d):
    if d.get("apagada"):
        return {
            "id": d["id"],
            "nombre": d["nombre"],
            "metros": 0,
            "oee": 0,
            "estado": "APAGADA",
            "tm": "00:00:00",
            "avance_real": 0
        }
    if d.get("estado") == "SIN TRABAJO CARGADO":
        return {
            "id": d["id"],
            "nombre": d["nombre"],
            "metros": 0,
            "oee": 0,
            "estado": "SIN TRABAJO CARGADO",
            "tm": "00:00:00",
            "avance_real": 0
        }
    return {
        "id": d["id"],
        "nombre": d["nombre"],
        "metros": int((str(d.get("cantidad", "0")).replace(",", ""))),
        "oee": d.get("oee", 0),
        "estado": d.get("estado", ""),
        "tm": d.get("tiempoMuerto", "00:00:00"),
        "avance_real": d.get("avanceReal", 0)
    }


# =========================
# VELOCIDAD ROLLING (ventana deslizante 5 min por máquina)
# =========================
from collections import deque as _deque
import math as _math

_VEL_WINDOWS: dict = {}          # mid -> deque[(ts, fab, corrida_id)]
_VEL_WINDOW_SEC = 300            # 5 minutos

def _rolling_velocity(mid: int, corrida_id: int, fab: float, ts: float) -> int:
    """Devuelve la velocidad en piezas/hr calculada sobre la ventana deslizante.
    Retorna 0 si no hay suficientes datos."""
    dq = _VEL_WINDOWS.setdefault(mid, _deque())

    # Descartar puntos de corridas anteriores
    while dq and dq[0][2] != corrida_id:
        dq.popleft()

    # Añadir lectura actual
    dq.append((ts, fab, corrida_id))

    # Descartar puntos fuera de la ventana de tiempo
    cutoff = ts - _VEL_WINDOW_SEC
    while len(dq) > 1 and dq[0][0] < cutoff:
        dq.popleft()

    if len(dq) < 2:
        return 0

    oldest_ts, oldest_fab, _ = dq[0]
    newest_ts, newest_fab, _ = dq[-1]
    dt = newest_ts - oldest_ts
    if dt < 10:          # menos de 10 seg → demasiado ruidoso
        return 0

    vel = (newest_fab - oldest_fab) / dt * 3600
    return max(0, int(round(vel)))


# =========================
# ESTABILIDAD MÁQUINA
# =========================

_STAB_WIN_SEC = 600              # ventana de 10 minutos

# mid -> deque[(ts, vel_raw)]  — para calcular variación de velocidad
_VEL_STAB_WIN: dict = {}

# mid -> deque[(ts, score)]    — historial de estabilidad para tendencia
_STAB_HIST: dict = {}


def _vel_variation_score(mid: int, vel_raw: int, ts: float) -> float:
    """Coeficiente de variación de velocidad en 10 min → score 0-100."""
    dq = _VEL_STAB_WIN.setdefault(mid, _deque())
    if vel_raw > 0:
        dq.append((ts, vel_raw))
    cutoff = ts - _STAB_WIN_SEC
    while len(dq) > 1 and dq[0][0] < cutoff:
        dq.popleft()
    vals = [v for _, v in dq if v > 0]
    if len(vals) < 5:
        return 100.0
    mean = sum(vals) / len(vals)
    if mean < 1:
        return 100.0
    # Solo penalizar caídas de velocidad: los aumentos (rampa/aceleración) no
    # son inestabilidad. Se toman los deltas negativos entre lecturas
    # consecutivas y se calcula su magnitud RMS relativa al promedio.
    drops = [vals[i] - vals[i - 1] for i in range(1, len(vals)) if vals[i] < vals[i - 1]]
    if not drops:
        return 100.0
    rms_drop = _math.sqrt(sum(d ** 2 for d in drops) / (len(vals) - 1))
    cov_down = rms_drop / mean
    return round(max(0.0, 100.0 - (cov_down / 0.20) * 100.0), 1)


def _stability_trend(mid: int, score: float, ts: float) -> str:
    """Registra el score y devuelve 'mejora', 'empeora' o 'estable'."""
    dq = _STAB_HIST.setdefault(mid, _deque())
    dq.append((ts, score))
    cutoff = ts - _STAB_WIN_SEC
    while len(dq) > 1 and dq[0][0] < cutoff:
        dq.popleft()
    if len(dq) < 10:
        return "estable"
    pts = list(dq)
    n = len(pts)
    half = n // 2
    avg_old = sum(s for _, s in pts[:half]) / half
    avg_new = sum(s for _, s in pts[half:]) / (n - half)
    delta = avg_new - avg_old
    if delta > 5:
        return "mejora"
    if delta < -5:
        return "empeora"
    return "estable"


def _compute_estabilidad(mid: int, vel_raw: int,
                         n_paros: int, seg_perdidos: int, n_microparos: int,
                         ts: float) -> dict:
    """Calcula el indicador Estabilidad Máquina (0-100) con 4 componentes."""
    # A (45%): tiempo entre paros — 0 paros=100, 5+ paros=0
    score_a = max(0.0, 100.0 - n_paros * 20.0)

    # B (25%): minutos perdidos en 10 min — 0=100, 10 min=0
    min_perdidos = seg_perdidos / 60.0
    score_b = max(0.0, 100.0 - (min_perdidos / 10.0) * 100.0)

    # C (20%): microparos en 10 min — 0=100, 8+=0
    score_c = max(0.0, 100.0 - n_microparos * 12.5)

    # D (10%): variación de velocidad (solo caídas, en 10 min)
    score_d = _vel_variation_score(mid, vel_raw, ts)

    total = round(
        0.45 * score_a + 0.25 * score_b + 0.20 * score_c + 0.10 * score_d,
        1
    )

    trend = _stability_trend(mid, total, ts)

    if total >= 97:
        color = "verde"
    elif total >= 90:
        color = "amarillo"
    else:
        color = "rojo"

    return {
        "estabilidadScore":      total,
        "estabilidadColor":      color,
        "estabilidadTrend":      trend,
        "estabScoreA":           round(score_a, 1),
        "estabScoreB":           round(score_b, 1),
        "estabScoreC":           round(score_c, 1),
        "estabScoreD":           round(score_d, 1),
        "estabNParos10m":        n_paros,
        "estabSegPerdidos10m":   seg_perdidos,
        "estabMicroparos10m":    n_microparos,
    }


# =========================
# WORKER LOOP
# =========================

def update_all_data_loop():
    global TARGETS_STATE

    last_machine_refresh = 0
    machines = []

    while True:
        start = time.time()
        errs = []

        try:
            # refrescar lista máquinas
            if (time.time() - last_machine_refresh) > MACHINE_LIST_REFRESH_SEC or not machines:
                try:
                    machines = get_machines_from_db()
                    last_machine_refresh = time.time()
                except Exception as e:
                    errs.append(f"get_machines_from_db: {e}")
                    machines = []

            # snapshot SQL principal
            snap = {}
            sql_ms = None
            try:
                snap, sql_ms = fetch_snapshot_all()
            except Exception as e:
                errs.append(f"fetch_snapshot_all: {e}")
                snap = {}

            # desglose de paros por concepto (turno activo)
            desglose_all = {}
            try:
                desglose_all = fetch_downtime_desglose_all()
            except Exception as e:
                errs.append(f"fetch_downtime_desglose_all: {e}")

            # tomar targets actuales de cache
            with CACHE_LOCK:
                cached_targets   = dict(DATA_CACHE.get("targets",   {}))
                cached_microbench = dict(DATA_CACHE.get("microbench", {}))
                cached_part_p75  = dict(DATA_CACHE.get("part_p75",  {}))

            # recalcular target SOLO si cambió la corrida actual
            for mid, row in snap.items():
                current_corrida = int(row.get("idCorridaActual") or 0)
                last_corrida = int(TARGETS_STATE.get(mid) or 0)

                # sin corrida actual -> limpiar target y estado
                if current_corrida <= 0:
                    TARGETS_STATE[mid] = 0
                    cached_targets.pop(mid, None)
                    cached_microbench.pop(mid, None)
                    cached_part_p75.pop(mid, None)
                    continue

                # si cambió la corrida, recalcula solo esa máquina
                if current_corrida != last_corrida:
                    try:
                        target_row = fetch_target_speed_for_machine(mid)
                        if target_row:
                            cached_targets[mid] = target_row
                        else:
                            cached_targets.pop(mid, None)

                        log.info(f"Target recalculado | machine={mid} | corrida={current_corrida}")
                    except Exception as e:
                        errs.append(f"fetch_target_speed_for_machine({mid}): {e}")

                    try:
                        microbench_row = fetch_microparos_benchmark_for_machine(mid)
                        if microbench_row:
                            cached_microbench[mid] = microbench_row
                        else:
                            cached_microbench.pop(mid, None)

                        log.info(f"Microbenchmark recalculado | machine={mid} | corrida={current_corrida}")
                    except Exception as e:
                        errs.append(f"fetch_microparos_benchmark_for_machine({mid}): {e}")

                    try:
                        part_p75_row = fetch_part_p75_for_machine(mid)
                        if part_p75_row:
                            cached_part_p75[mid] = part_p75_row
                        else:
                            cached_part_p75.pop(mid, None)

                        log.info(f"Part P75 recalculado | machine={mid} | corrida={current_corrida}")
                    except Exception as e:
                        errs.append(f"fetch_part_p75_for_machine({mid}): {e}")

                    TARGETS_STATE[mid] = current_corrida

            results_by_id = {}

            # Calcular velocidad rolling por máquina e inyectar en snap_row
            ts_now = time.time()
            for mid, row in snap.items():
                corrida_id = int(row.get("idCorridaActual") or 0)
                fab = float(row.get("corridaFabricado") or 0)
                if corrida_id > 0:
                    row["_velocidadRolling"] = _rolling_velocity(mid, corrida_id, fab, ts_now)
                else:
                    row["_velocidadRolling"] = 0
                    _VEL_WINDOWS.pop(mid, None)   # limpiar ventana si no hay corrida

            if machines:
                now = datetime.now() + MEXICO_UTC_OFFSET
                with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
                    futs = {
                        ex.submit(
                            prepare_machine_data,
                            m,
                            now,
                            snap.get(m["id"]),
                            cached_targets.get(m["id"]),
                            cached_microbench.get(m["id"]),
                            cached_part_p75.get(m["id"]),
                            desglose_all.get(m["id"])
                        ): m
                        for m in machines
                    }
                    for fut in as_completed(futs):
                        m = futs[fut]
                        try:
                            results_by_id[m["id"]] = fut.result()
                        except Exception as e:
                            errs.append(f"machine {m.get('ip')} {m.get('nombre')}: {e}")
                            results_by_id[m["id"]] = {"id": m["id"], "nombre": m["nombre"], "apagada": True}

            results = [
                results_by_id.get(m["id"], {"id": m["id"], "nombre": m["nombre"], "apagada": True})
                for m in machines
            ]
            mini = {"maquinas": [build_mini_from_machine_data(d) for d in results]}

        except Exception as e:
            log.exception("Worker crash (ciclo)")
            errs.append(f"worker crash: {e}")
            results = []
            mini = {"maquinas": []}
            sql_ms = None
            cached_targets = {}
            cached_microbench = {}
            cached_part_p75 = {}

        latency_ms = round((time.time() - start) * 1000, 2)

        with CACHE_LOCK:
            DATA_CACHE["machines"] = results
            DATA_CACHE["mini"] = mini
            DATA_CACHE["targets"] = cached_targets
            DATA_CACHE["microbench"] = cached_microbench
            DATA_CACHE["part_p75"] = cached_part_p75
            DATA_CACHE["last_update"] = datetime.now().isoformat()
            DATA_CACHE["last_update_ts"] = time.time()
            DATA_CACHE["last_latency_ms"] = latency_ms
            DATA_CACHE["last_sql_ms"] = sql_ms
            DATA_CACHE["errors"] = errs[-10:]

        log.info(f"Ciclo | machines={len(machines)} | sql_ms={sql_ms} | latency_ms={latency_ms} | errs={len(errs)}")
        for e in errs[-3:]:
            log.warning(f"Worker err: {e}")

        elapsed = time.time() - start
        sleep_for = max(0.1, UPDATE_INTERVAL_SEC - elapsed)
        log.info(f"Sleep_for={round(sleep_for,2)}s | elapsed={round(elapsed,2)}s | target={UPDATE_INTERVAL_SEC}s")
        time.sleep(sleep_for)


def start_background_updater():
    log.info("Iniciando worker de actualización en background...")
    t = threading.Thread(target=update_all_data_loop, daemon=True)
    t.start()


def _ai_enabled():
    val = get_setting("ai", "enabled", "AI_ENABLED", "false")
    return str(val).strip().lower() in ("1", "true", "yes", "si")

def ai_loop():
    MAX_LEN = 300

    import random

    def band(x, low, high):
        try:
            x = float(x)
        except Exception:
            x = 0.0
        if x <= low:
            return "bajo"
        if x >= high:
            return "alto"
        return "medio"

    def tm_band(tm_str: str) -> str:
        # Espera "HH:MM:SS"
        try:
            hh = int(str(tm_str).split(":")[0])
        except Exception:
            hh = 0
        return "alto" if hh >= 1 else "bajo"

    while True:
        try:
            if not _ai_enabled():
                time.sleep(2)
                continue

            interval = int(get_setting("ai", "interval_sec", "AI_INTERVAL_SEC", "600") or 600)

            with CACHE_LOCK:
                machines = list(DATA_CACHE["machines"])

            if not machines:
                time.sleep(5)
                continue

            for m in machines:
                if m.get("apagada") or m.get("estado") in ("SIN TRABAJO CARGADO", "APAGADA"):
                    continue

                machine_id = m.get("id")

                # --- Bandas (SIN NÚMEROS EN SALIDA) ---
                oee_b  = band(m.get("oee"), 55, 75)
                disp_b = band(m.get("disponibilidad"), 70, 90)
                rend_b = band(m.get("rendimiento"), 75, 92)
                cal_b  = band(m.get("calidad"), 95, 99)

                tm_str = str(m.get("tiempoMuerto") or "00:00:00")
                tm_b = tm_band(tm_str)

                try:
                    ar = float(m.get("avanceReal") or 0)
                except Exception:
                    ar = 0.0
                try:
                    at = float(m.get("avanceTeorico") or 0)
                except Exception:
                    at = 0.0

                # si real está claramente abajo del teórico => atrasado
                avance_rel = "atrasado" if (ar + 5) < at else "en línea"

                with CACHE_LOCK:
                    last = (DATA_CACHE.get("ai", {}).get(machine_id, {}) or {}).get("text", "")

                system_prompt = (
                    "Eres el supervisor de producción IA de una planta de cajas de cartón corrugado. "
                    "Hablas DIRECTO al operador con recomendaciones concretas y accionables. "
                    "Tu mensaje SIEMPRE cubre 3 puntos, en este orden: "
                    "1) ESTABILIDAD: si hay indicadores mal, desglosa al operador los números de CADA "
                    "indicador malo (paros, minutos perdidos, microparos, velocidad inestable en los "
                    "últimos 10 min) y recomienda AJUSTAR LA MÁQUINA para evitar más paros; si todos "
                    "están bien, dile que la máquina está estable y puede SUBIR VELOCIDAD. "
                    "2) VELOCIDAD: NUNCA dictes una velocidad exacta ni cites números de pzas/hr como orden. "
                    "Solo sugiere SUBIR, BAJAR o MANTENER velocidad según la 'acción de velocidad' que te doy, "
                    "y da el comparativo velocidad promedio actual vs META para que el operador vea por qué. "
                    "3) FRECUENCIA PAROS: compara la corrida ACTUAL vs la ANTERIOR usando el formato "
                    "'1 paro cada N min'; indica si MEJORA (más minutos entre paros = menos paros) "
                    "o EMPEORA (menos minutos entre paros = más paros). "
                    "REGLAS: usa solo los números dados, no inventes datos ni causas; español; "
                    "1 sola línea tipo ticker; máximo 300 caracteres."
                )

                seed = random.randint(1, 9999)

                # --- Velocidad recomendada: necesaria para alcanzar META+5% en lo que resta ---
                def _ai_int(v):
                    try: return int(str(v).replace(",", "").replace(".", ""))
                    except Exception: return 0

                _meta_raw  = _ai_int(m.get("velocidadObjetivoRaw"))
                _neta_raw  = _ai_int(m.get("velNetaCorrida"))
                _fab       = _ai_int(m.get("cantidadCorrida"))
                _pedido    = _ai_int(m.get("cantidadPedido"))
                _vel_act   = m.get("velocidadPromedioCorrida") or "0"

                _inalcanzable = False   # True = meta+5% no es alcanzable en lo restante

                if _meta_raw > 0:
                    _target  = _meta_raw * 1.05   # META + 5 %
                    _vel_max = int(m.get("velocidadMaxRaw") or 0)
                    if _neta_raw > 0 and _fab > 0 and _pedido > _fab:
                        _piezas_falt  = _pedido - _fab
                        _seg_neto_act = _fab    * 3600.0 / _neta_raw
                        _seg_neto_tot = _pedido * 3600.0 / _target
                        _seg_restante = _seg_neto_tot - _seg_neto_act
                        if _seg_restante > 60:
                            _vn = int(round(_piezas_falt * 3600.0 / _seg_restante))
                            if _vel_max > 0 and _vn > _vel_max:
                                _inalcanzable = True
                        else:
                            _inalcanzable = True
                    else:
                        _inalcanzable = True

                # --- Paros en formato "min/paro" (igual que el panel FRECUENCIA PAROS) ---
                _pph_act   = float(m.get("parosPorHoraActual")   or 0)
                _pph_ant   = float(m.get("parosPorHoraAnterior") or 0)
                _pph_delta = float(m.get("parosPorHoraDelta")    or 0)
                _tend      = "MEJORA" if _pph_delta < 0 else ("EMPEORA" if _pph_delta > 0 else "IGUAL")
                _mpp_act   = round(60.0 / _pph_act, 1) if _pph_act > 0 else None
                _mpp_ant   = round(60.0 / _pph_ant, 1) if _pph_ant > 0 else None
                _paros_act_str = f"1 paro c/{_mpp_act} min" if _mpp_act else "--"
                _paros_ant_str = f"1 paro c/{_mpp_ant} min" if _mpp_ant else "--"

                # --- Estabilidad Máquina: desglose precalculado de indicadores malos ---
                _estab_score = m.get("estabilidadScore")
                _estab_trend = m.get("estabilidadTrend") or "estable"
                _estab_issues = []
                if _estab_score is not None:
                    _n_paros10 = int(m.get("estabNParos10m") or 0)
                    _min_perd10 = round((m.get("estabSegPerdidos10m") or 0) / 60.0, 1)
                    _micro10 = int(m.get("estabMicroparos10m") or 0)
                    if float(m.get("estabScoreA") or 100) < 80:
                        _estab_issues.append(
                            f"TIEMPO ENTRE PAROS mal: {_n_paros10} paros en los últimos 10 min"
                        )
                    if float(m.get("estabScoreB") or 100) < 80:
                        _estab_issues.append(
                            f"MINUTOS PERDIDOS mal: {_min_perd10} min perdidos en los últimos 10 min"
                        )
                    if float(m.get("estabScoreC") or 100) < 80:
                        _estab_issues.append(
                            f"MICROPAROS mal: {_micro10} microparos (<5 min) en los últimos 10 min"
                        )
                    if float(m.get("estabScoreD") or 100) < 80:
                        _estab_issues.append(
                            "VELOCIDAD INESTABLE: caídas repetidas de velocidad en los últimos 10 min"
                        )
                if _estab_issues:
                    _estab_txt = (
                        f"Estabilidad {_estab_score}/100 (tendencia {_estab_trend}). "
                        f"Indicadores mal: " + "; ".join(_estab_issues) + ". "
                        "RECOMENDACIÓN A DAR: ajustar la máquina para evitar más paros."
                    )
                else:
                    _estab_txt = (
                        f"Estabilidad {_estab_score if _estab_score is not None else '--'}/100 "
                        f"(tendencia {_estab_trend}). Todos los indicadores bien. "
                        "RECOMENDACIÓN A DAR: la máquina está estable, puede subir velocidad."
                    )

                _vel_act_raw = _ai_int(_vel_act)
                _vel_comp = (
                    f"promedio actual {_vel_act} pzas/hr vs META "
                    f"{f'{_meta_raw:,}' if _meta_raw else '--'} pzas/hr"
                )
                if _estab_issues:
                    _vel_action = "BAJAR velocidad (o mantener) mientras se ajusta la máquina"
                elif _meta_raw and _vel_act_raw < _meta_raw:
                    _vel_action = "SUBIR velocidad (va por debajo de la META)"
                else:
                    _vel_action = "MANTENER velocidad (ya cumple la META)"

                if _inalcanzable:
                    user_prompt = (
                        f"Variante {seed}. Máquina: {m.get('nombre')}. Corrida: {m.get('partActual') or 'sin parte'}. "
                        f"VELOCIDAD — {_vel_comp}; la corrida lleva retraso y la meta ya no es recuperable. "
                        f"Acción de velocidad: {_vel_action}. "
                        f"NO dictes ninguna velocidad exacta como orden; solo sugiere subir/bajar/mantener. "
                        f"FRECUENCIA PAROS — corrida actual: {_paros_act_str}; "
                        f"corrida anterior: {_paros_ant_str}; tendencia: {_tend} "
                        f"(más minutos entre paros = menos paros = mejor). "
                        f"ESTABILIDAD MÁQUINA — {_estab_txt} "
                        f"Último mensaje mostrado: '{last}'. No lo repitas. "
                        "Escribe 1 línea tipo ticker: primero desglosa los indicadores de estabilidad malos con sus números "
                        "y recomienda ajustar máquina (o di que está estable si todo bien); "
                        "luego sugiere subir/bajar/mantener velocidad con el comparativo actual vs META; "
                        "luego compara paros en formato '1 paro cada N min' e indica si mejora o empeora. "
                        "Omite comparación de paros si corrida anterior es '--'. Máximo 300 caracteres."
                    )
                else:
                    user_prompt = (
                        f"Variante {seed}. Máquina: {m.get('nombre')}. Corrida: {m.get('partActual') or 'sin parte'}. "
                        f"VELOCIDAD — {_vel_comp}. "
                        f"Acción de velocidad: {_vel_action}. "
                        f"NO dictes ninguna velocidad exacta como orden; solo sugiere subir/bajar/mantener. "
                        f"FRECUENCIA PAROS — corrida actual: {_paros_act_str}; "
                        f"corrida anterior: {_paros_ant_str}; tendencia: {_tend} "
                        f"(más minutos entre paros = menos paros = mejor). "
                        f"ESTABILIDAD MÁQUINA — {_estab_txt} "
                        f"Último mensaje mostrado: '{last}'. No lo repitas. "
                        "Escribe 1 línea tipo ticker: primero desglosa los indicadores de estabilidad malos con sus números "
                        "y recomienda ajustar máquina (o di que está estable y puede subir velocidad si todo bien); "
                        "luego sugiere subir/bajar/mantener velocidad con el comparativo actual vs META; "
                        "luego compara paros en formato '1 paro cada N min' e indica si mejora o empeora. "
                        "Omite comparación de paros si corrida anterior es '--'. Máximo 300 caracteres."
                    )

                messages = [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ]

                text = ""
                real_model = None
                provider = None

                try:
                    text, real_model, provider = chat(messages)
                except Exception as e:
                    log.warning(f"AI call err: {e}")

                text = (text or "").strip()
                log.info(f"AI RAW | machine={machine_id} | raw='{text[:200]}'")

                chosen = text

                # --- Fallback local SOLO si realmente vino vacío ---
                if not chosen:
                    if _estab_issues:
                        vel_txt = f"Sugerencia: baja o mantén velocidad y ajusta la máquina ({_vel_comp})."
                    elif _meta_raw and _vel_act_raw < _meta_raw:
                        vel_txt = f"Sugerencia: sube velocidad, vas por debajo de la META ({_vel_comp})."
                    else:
                        vel_txt = f"Sugerencia: mantén velocidad, ya cumples la META ({_vel_comp})."

                    if _pph_ant and _pph_ant > 0:
                        if _pph_delta < 0:
                            paro_txt = (f"Paros/hora {_pph_act} vs {_pph_ant} anterior: "
                                        f"MEJORA {abs(_pph_delta)}.")
                        elif _pph_delta > 0:
                            paro_txt = (f"Paros/hora {_pph_act} vs {_pph_ant} anterior: "
                                        f"EMPEORA +{_pph_delta}.")
                        else:
                            paro_txt = f"Paros/hora {_pph_act}: igual que la corrida anterior."
                    else:
                        paro_txt = f"Paros/hora actual: {_pph_act} (sin corrida anterior)."

                    if "Todos los indicadores bien" in _estab_txt:
                        estab_fb = "Máquina estable, puede subir velocidad. "
                    else:
                        estab_fb = "Estabilidad baja: ajusta la máquina para evitar más paros. "

                    chosen = f"{estab_fb}{vel_txt} {paro_txt}"

                # Limpieza: 1 sola línea (conservamos los números)
                chosen = " ".join(chosen.split()).strip()

                # Recorte sin cortar palabra
                if len(chosen) > MAX_LEN:
                    chosen = chosen[:MAX_LEN].rsplit(" ", 1)[0].rstrip(".,;:- ") + "..."

                with CACHE_LOCK:
                    DATA_CACHE["ai"][machine_id] = {
                        "text": chosen,
                        "ts": datetime.now().isoformat(),
                        "model": real_model,
                        "provider": provider
                    }

                log.info(
                    f"AI | machine={machine_id} | provider={provider} | "
                    f"model={real_model} | text='{chosen}'"
                )

            time.sleep(interval)

        except Exception as e:
            log.warning(f"AI loop err: {e}")
            time.sleep(10)



def start_ai_loop():
    log.info("Iniciando loop de IA (opcional)...")
    t = threading.Thread(target=ai_loop, daemon=True)
    t.start()



# =========================
# MEDIA + TICKER HELPERS
# =========================

def ensure_machine_media_folder(machine_id: int):
    path = os.path.join(MACHINES_MEDIA_DIR, str(machine_id))
    os.makedirs(path, exist_ok=True)
    return path


def _admin_key_ok(req) -> bool:
    expected = os.getenv("INFOBOX_ADMIN_KEY", "").strip()
    if not expected:
        return False
    k = (req.args.get("key") or req.headers.get("X-InfoBox-Key") or "").strip()
    return k == expected


def _ensure_ticker_table(cursor):
    """Create InfoboxTicker table if it doesn't exist."""
    cursor.execute("""
        IF NOT EXISTS (
            SELECT 1 FROM sys.tables
            WHERE name = 'InfoboxTicker'
              AND schema_id = SCHEMA_ID('Administracion')
        )
        CREATE TABLE Administracion.InfoboxTicker (
            id        INT IDENTITY(1,1) PRIMARY KEY,
            orden     INT           NOT NULL DEFAULT 0,
            mensaje   NVARCHAR(1000) NOT NULL,
            duracion  INT           NOT NULL DEFAULT 6,
            activo    BIT           NOT NULL DEFAULT 1,
            importancia NVARCHAR(10) NOT NULL DEFAULT 'baja'
        )
    """)


def _read_ticker_all():
    try:
        conn = get_connection()
        cursor = conn.cursor()
        _ensure_ticker_table(cursor)
        conn.commit()
        cursor.execute("""
            SELECT mensaje, duracion, activo, importancia
            FROM Administracion.InfoboxTicker
            ORDER BY orden, id
        """)
        items = []
        for row in cursor.fetchall():
            msg = (row[0] or "").strip()
            if not msg:
                continue
            try:
                dur = max(2, int(row[1] or 6))
            except Exception:
                dur = 6
            activo = 1 if row[2] else 0
            imp = (row[3] or "baja").strip().lower()
            if imp not in ("baja", "media", "alta"):
                imp = "baja"
            items.append({"mensaje": msg, "duracion": dur, "activo": activo, "importancia": imp})
        conn.close()

        # One-time CSV migration: if DB is empty and CSV has data, import it
        if not items and os.path.exists(TICKER_CSV):
            items = _read_ticker_csv_legacy()
            if items:
                _write_ticker_all(items)

        return items
    except Exception as e:
        # Fallback to CSV while DB is unavailable (e.g. tunnel not up yet)
        try:
            return _read_ticker_csv_legacy()
        except Exception:
            return []


def _read_ticker_csv_legacy():
    """Read ticker from old CSV file (legacy / fallback only)."""
    if not os.path.exists(TICKER_CSV):
        return []
    items = []
    with open(TICKER_CSV, "r", newline="", encoding="utf-8-sig") as f:
        sample = f.read(4096)
        f.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;")
        except Exception:
            class SimpleDialect(csv.excel):
                delimiter = ","
            dialect = SimpleDialect()
        reader = csv.DictReader(f, dialect=dialect)
        for row in reader:
            msg = (row.get("mensaje") or "").strip()
            if not msg:
                continue
            activo_raw = str(row.get("activo", "1")).strip().lower()
            activo = 1 if activo_raw in ("1", "true", "si", "yes", "y") else 0
            try:
                dur = max(2, int(str(row.get("duracion", "6")).strip()))
            except Exception:
                dur = 6
            imp = (row.get("importancia") or "baja").strip().lower()
            if imp not in ("baja", "media", "alta"):
                imp = "baja"
            items.append({"mensaje": msg, "duracion": dur, "activo": activo, "importancia": imp})
    return items


def _write_ticker_all(items):
    try:
        conn = get_connection()
        cursor = conn.cursor()
        _ensure_ticker_table(cursor)
        cursor.execute("DELETE FROM Administracion.InfoboxTicker")
        for i, it in enumerate(items):
            msg = str(it.get("mensaje", "")).strip()
            if not msg:
                continue
            try:
                dur = max(2, int(it.get("duracion", 6)))
            except Exception:
                dur = 6
            activo = 1 if str(it.get("activo", 1)).strip().lower() in ("1", "true", "si", "yes", "y") else 0
            imp = str(it.get("importancia", "baja")).strip().lower()
            if imp not in ("baja", "media", "alta"):
                imp = "baja"
            cursor.execute(
                "INSERT INTO Administracion.InfoboxTicker (orden, mensaje, duracion, activo, importancia) VALUES (?, ?, ?, ?, ?)",
                (i, msg, dur, activo, imp)
            )
        conn.commit()
        conn.close()
    except Exception:
        # Fallback: keep writing to CSV so data isn't lost if DB is temporarily down
        try:
            os.makedirs(os.path.dirname(TICKER_CSV), exist_ok=True)
            tmp = TICKER_CSV + ".tmp"
            with open(tmp, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["mensaje", "duracion", "activo", "importancia"])
                for it in items:
                    msg = str(it.get("mensaje", "")).strip()
                    if not msg:
                        continue
                    try:
                        dur = max(2, int(it.get("duracion", 6)))
                    except Exception:
                        dur = 6
                    activo = 1 if str(it.get("activo", 1)).strip().lower() in ("1", "true", "si", "yes", "y") else 0
                    imp = str(it.get("importancia", "baja")).strip().lower()
                    if imp not in ("baja", "media", "alta"):
                        imp = "baja"
                    w.writerow([msg, dur, activo, imp])
            os.replace(tmp, TICKER_CSV)
        except Exception:
            pass


def _admin_logged_in():
    return session.get("infobox_admin") is True


# ---------- Machines enabled/disabled config ----------

def _ensure_machines_cfg_table(cursor):
    cursor.execute("""
        IF NOT EXISTS (
            SELECT 1 FROM sys.tables
            WHERE name = 'InfoboxMachinesCfg'
              AND schema_id = SCHEMA_ID('Administracion')
        )
        CREATE TABLE Administracion.InfoboxMachinesCfg (
            machine_id INT PRIMARY KEY,
            enabled    BIT NOT NULL DEFAULT 1
        )
    """)


def _read_machines_cfg() -> dict:
    """Returns {machine_id_str: bool} — True = enabled (default)."""
    try:
        conn = get_connection()
        cursor = conn.cursor()
        _ensure_machines_cfg_table(cursor)
        conn.commit()
        cursor.execute("SELECT machine_id, enabled FROM Administracion.InfoboxMachinesCfg")
        result = {str(row[0]): bool(row[1]) for row in cursor.fetchall()}
        conn.close()

        # One-time JSON migration
        if not result and os.path.exists(MACHINES_CFG_JSON):
            try:
                with open(MACHINES_CFG_JSON, "r", encoding="utf-8") as f:
                    legacy = json.load(f)
                if legacy:
                    _write_machines_cfg({k: bool(v) for k, v in legacy.items()})
                    return {k: bool(v) for k, v in legacy.items()}
            except Exception:
                pass

        return result
    except Exception:
        # Fallback to JSON file if DB is unavailable
        try:
            if os.path.exists(MACHINES_CFG_JSON):
                with open(MACHINES_CFG_JSON, "r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception:
            pass
        return {}


def _write_machines_cfg(cfg: dict):
    try:
        conn = get_connection()
        cursor = conn.cursor()
        _ensure_machines_cfg_table(cursor)
        cursor.execute("DELETE FROM Administracion.InfoboxMachinesCfg")
        for mid, enabled in cfg.items():
            cursor.execute(
                "INSERT INTO Administracion.InfoboxMachinesCfg (machine_id, enabled) VALUES (?, ?)",
                (int(mid), 1 if enabled else 0)
            )
        conn.commit()
        conn.close()
    except Exception:
        # Fallback to JSON file
        try:
            os.makedirs(DATA_DIR, exist_ok=True)
            tmp = MACHINES_CFG_JSON + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(cfg, f)
            os.replace(tmp, MACHINES_CFG_JSON)
        except Exception:
            pass


def _require_admin():
    if not _admin_logged_in():
        return redirect(url_for("infobox_admin_login"))
    return None


# =========================
# ROUTES
# =========================

@app.errorhandler(500)
def error_500(e):
    """En vez de pantalla en blanco, mostrar página que reintenta sola cada 5 s."""
    return (
        """<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta http-equiv="refresh" content="5">
  <title>Reconectando…</title>
  <style>
    body{background:#0b0f14;color:#e5e7eb;font-family:system-ui,sans-serif;
         display:flex;align-items:center;justify-content:center;height:100vh;margin:0}
    .box{text-align:center}
    .spin{width:48px;height:48px;border:5px solid #263241;border-top-color:#3ea6ff;
          border-radius:50%;margin:0 auto 20px;animation:r 1s linear infinite}
    @keyframes r{to{transform:rotate(360deg)}}
    h1{font-size:1.4rem;margin:0 0 8px}
    p{color:#94a3b8;margin:0}
  </style>
</head>
<body>
  <div class="box">
    <div class="spin"></div>
    <h1>Reconectando con el servidor…</h1>
    <p>Se perdió momentáneamente la conexión. Reintentando automáticamente cada 5 segundos.</p>
  </div>
</body>
</html>""",
        500,
        {"Retry-After": "5", "Cache-Control": "no-store"},
    )


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/maquinas")
def lista_maquinas():
    machines = get_machines_from_db()
    return render_template("dashboard.html", machines=machines)


@app.route("/mach<int:machine_id>")
def maquina(machine_id):
    machines = get_machines_from_db()
    machine = next((m for m in machines if m["id"] == machine_id), None)
    if not machine:
        return "Máquina no encontrada", 404
    return render_template("maquina.html", machine=machine, ai_enabled=_ai_enabled())


@app.route("/monitor")
def monitor():
    machines = get_machines_from_db()
    machines = sorted(machines, key=lambda m: m["id"])
    if not machines:
        return "No hay máquinas disponibles", 404
    try:
        selected_id = int(request.args.get("maquina", ""))
    except (TypeError, ValueError):
        selected_id = None
    if selected_id is None or not any(m["id"] == selected_id for m in machines):
        selected_id = machines[0]["id"]
    machines_lite = [{"id": m["id"], "nombre": m["nombre"]} for m in machines]
    return render_template(
        "monitor.html",
        machines=machines_lite,
        selected_id=selected_id,
        ai_enabled=_ai_enabled(),
    )


@app.route("/comparar")
def comparar():
    machines = get_machines_from_db()
    machines = sorted(machines, key=lambda m: m["id"])
    machines_lite = [{"id": m["id"], "nombre": m["nombre"]} for m in machines]
    return render_template("comparar.html", machines=machines_lite)


@app.route("/trasline")
def trasline():
    return redirect(url_for("monitor", maquina=5))


@app.route("/dro")
def dro():
    return redirect(url_for("monitor", maquina=3))


@app.route("/api/data")
def api_data():
    with CACHE_LOCK:
        return jsonify(DATA_CACHE["machines"])

@app.route("/api/ai/machine/<int:machine_id>")
def api_ai_machine(machine_id):
    if not _ai_enabled():
        return jsonify({"enabled": False, "text": ""})

    with CACHE_LOCK:
        payload = DATA_CACHE.get("ai", {}).get(machine_id)

    if not payload:
        return jsonify({"enabled": True, "text": "IA: sin mensaje aún..."})

    return jsonify({"enabled": True, **payload})



@app.route("/api/machine/<int:machine_id>")
def api_machine(machine_id):
    with CACHE_LOCK:
        machine = next((m for m in DATA_CACHE["machines"] if m.get("id") == machine_id), None)
    if not machine:
        return jsonify({"error": "Máquina no encontrada"}), 404
    return jsonify(machine)


@app.route("/api/mini_dashboard")
def api_mini_dashboard():
    with CACHE_LOCK:
        return jsonify({
            "last_update": DATA_CACHE["last_update"],
            "errors": DATA_CACHE["errors"],
            **DATA_CACHE["mini"]
        })


@app.route("/api/debug/estabilidad/<int:machine_id>")
def api_debug_estabilidad(machine_id):
    dq = _VEL_STAB_WIN.get(machine_id)
    lecturas = [{"ts": round(t, 1), "hace_seg": round(time.time() - t, 1), "vel": v}
                for t, v in list(dq)] if dq else []
    vals = [r["vel"] for r in lecturas if r["vel"] > 0]
    resp = {"machine_id": machine_id, "n_lecturas": len(lecturas), "lecturas": lecturas}
    if len(vals) >= 2:
        mean = sum(vals) / len(vals)
        resp["promedio"] = round(mean, 1)
        drops = [vals[i] - vals[i - 1] for i in range(1, len(vals)) if vals[i] < vals[i - 1]]
        resp["caidas"] = drops
        if drops and mean >= 1:
            rms_drop = _math.sqrt(sum(d ** 2 for d in drops) / (len(vals) - 1))
            resp["rms_caidas"] = round(rms_drop, 1)
            resp["cov_caidas_pct"] = round(rms_drop / mean * 100, 1)
            resp["score"] = round(max(0.0, 100.0 - ((rms_drop / mean) / 0.20) * 100.0), 1)
        else:
            resp["score"] = 100.0
    return jsonify(resp)


@app.route("/api/status")
def api_status():
    with CACHE_LOCK:
        last_ts = DATA_CACHE.get("last_update_ts")
        age_s = None if not last_ts else round(time.time() - last_ts, 2)

        machines_count = len(DATA_CACHE.get("machines") or [])
        last_latency_ms = DATA_CACHE.get("last_latency_ms")
        last_sql_ms = DATA_CACHE.get("last_sql_ms")
        errors_last10 = (DATA_CACHE.get("errors") or [])[-10:]

    if last_ts is None:
        semaforo = "ROJO"
        reason = "SIN_UPDATE"
    elif age_s <= 3:
        semaforo = "VERDE"
        reason = "OK"
    elif age_s <= 10:
        semaforo = "AMARILLO"
        reason = "CACHE_ATRASADO"
    else:
        semaforo = "ROJO"
        reason = "WORKER_ATORADO_O_DEPENDENCIA_CAIDA"

    return jsonify({
        "semaforo": semaforo,
        "reason": reason,
        "cache_age_seconds": age_s,
        "machines_count": machines_count,
        "worker_errors_last10": errors_last10,
        "last_update_latency_ms": last_latency_ms,
        "last_sql_ms": last_sql_ms,
        "last_update_iso": DATA_CACHE.get("last_update"),
        "public_ip": get_public_ip()
    })


@app.route("/api/machines")
def api_machines():
    machines = get_machines_from_db()
    cfg = _read_machines_cfg()
    result = []
    for m in machines:
        ensure_machine_media_folder(m["id"])
        # default enabled=True; only False when explicitly set to false
        if cfg.get(str(m["id"]), True) is not False:
            result.append(m)
    return jsonify({"machines": result})


@app.get("/media/machines/<int:machine_id>/<path:filename>")
def serve_machine_media(machine_id: int, filename: str):
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED_EXT:
        abort(404)
    if gcs_enabled():
        url = gcs_signed_url(machine_id, filename)
        if url:
            from flask import redirect as _redirect
            return _redirect(url)
        abort(404)
    folder = ensure_machine_media_folder(machine_id)
    return send_from_directory(folder, filename)


@app.get("/api/infobox/machine/<int:machine_id>/media")
def infobox_machine_media(machine_id: int):
    if gcs_enabled():
        files = gcs_list(machine_id)
        return jsonify({"machine_id": machine_id, "files": files})
    folder = ensure_machine_media_folder(machine_id)
    files = []
    for name in sorted(os.listdir(folder)):
        ext = os.path.splitext(name)[1].lower()
        if ext in ALLOWED_EXT:
            files.append({
                "name": name,
                "url": f"/media/machines/{machine_id}/{name}",
                "type": "video" if ext in (".mp4", ".mov") else "image"
            })
    return jsonify({"machine_id": machine_id, "files": files})


@app.get("/api/infobox/ticker")
def infobox_ticker():
    """Public ticker endpoint — always reads from Azure SQL (same source as admin)."""
    all_items = _read_ticker_all()
    active = [
        {
            "mensaje": it["mensaje"],
            "duracion": max(2, it.get("duracion", 6)),
            "importancia": it.get("importancia", "baja"),
        }
        for it in all_items
        if it.get("activo", True)
    ]
    return jsonify({"items": active})


@app.route("/infobox")
def infobox():
    return render_template("infobox.html")


# =========================
# ADMIN LOGIN
# =========================

@app.get("/infobox/admin/login")
def infobox_admin_login():
    return render_template("infobox_admin_login.html")


@app.post("/infobox/admin/login")
def infobox_admin_login_post():
    u = (request.form.get("user") or "").strip()
    p = (request.form.get("pass") or "").strip()

    good_u = os.getenv("INFOBOX_ADMIN_USER", "admin")
    good_p = os.getenv("INFOBOX_ADMIN_PASS", "IPSL-2026")

    if u == good_u and p == good_p:
        session["infobox_admin"] = True
        return redirect(url_for("infobox_admin_page"))

    return render_template("infobox_admin_login.html", error="Usuario o clave incorrectos")


@app.get("/infobox/admin/logout")
def infobox_admin_logout():
    session.pop("infobox_admin", None)
    return redirect(url_for("infobox_admin_login"))


@app.get("/infobox/admin")
def infobox_admin_page():
    r = _require_admin()
    if r:
        return r
    return render_template("infobox_admin.html")


@app.get("/api/infobox/admin/ticker")
def infobox_admin_get_ticker():
    if not _admin_logged_in():
        return jsonify({"error": "No autorizado"}), 401
    return jsonify({"items": _read_ticker_all()})


@app.post("/api/infobox/admin/ticker")
def infobox_admin_save_ticker():
    if not _admin_logged_in():
        return jsonify({"error": "No autorizado"}), 401

    data = request.get_json(silent=True) or {}
    items = data.get("items") or []

    if not isinstance(items, list):
        return jsonify({"error": "Formato inválido (items debe ser lista)"}), 400

    _write_ticker_all(items)
    return jsonify({"ok": True, "items": _read_ticker_all()})


# ----- Admin: Máquinas habilitadas/deshabilitadas -----

@app.get("/api/infobox/admin/machines")
def admin_machines_get():
    if not _admin_logged_in():
        return jsonify({"error": "No autorizado"}), 401
    all_machines = get_machines_from_db()
    cfg = _read_machines_cfg()
    result = []
    for m in all_machines:
        result.append({
            "id": m["id"],
            "nombre": m["nombre"],
            "enabled": cfg.get(str(m["id"]), True) is not False
        })
    return jsonify({"machines": result})


@app.post("/api/infobox/admin/machines")
def admin_machines_save():
    if not _admin_logged_in():
        return jsonify({"error": "No autorizado"}), 401
    data = request.get_json(silent=True) or {}
    machines = data.get("machines") or []
    cfg = {}
    for item in machines:
        mid = str(item.get("id", ""))
        if mid:
            cfg[mid] = bool(item.get("enabled", True))
    _write_machines_cfg(cfg)
    return jsonify({"ok": True})


# ----- Admin: Medios por Máquina -----

@app.get("/api/infobox/admin/machine/<int:machine_id>/media")
def admin_machine_media_list(machine_id: int):
    if not _admin_logged_in():
        return jsonify({"error": "No autorizado"}), 401
    if gcs_enabled():
        files = gcs_list(machine_id)
        return jsonify({"machine_id": machine_id, "files": files, "gcs": True})
    folder = ensure_machine_media_folder(machine_id)
    files = []
    for name in sorted(os.listdir(folder)):
        ext = os.path.splitext(name)[1].lower()
        if ext in ALLOWED_EXT:
            files.append({
                "name": name,
                "url": f"/media/machines/{machine_id}/{name}",
                "type": "video" if ext in (".mp4", ".mov") else "image"
            })
    return jsonify({"machine_id": machine_id, "files": files, "gcs": False})


@app.post("/api/infobox/admin/machine/<int:machine_id>/media/upload")
def admin_machine_media_upload(machine_id: int):
    if not _admin_logged_in():
        return jsonify({"error": "No autorizado"}), 401
    if "file" not in request.files:
        return jsonify({"error": "Sin archivo"}), 400
    f = request.files["file"]
    if not f.filename:
        return jsonify({"error": "Nombre de archivo vacío"}), 400
    filename = secure_filename(f.filename)
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED_EXT:
        return jsonify({"error": f"Tipo no permitido: {ext}"}), 400
    data = f.read()
    content_type = f.content_type or "application/octet-stream"
    if gcs_enabled():
        result = gcs_upload(machine_id, filename, data, content_type)
        if result is None:
            return jsonify({"error": "Error al subir a GCS"}), 500
    else:
        folder = ensure_machine_media_folder(machine_id)
        dest = os.path.join(folder, filename)
        with open(dest, "wb") as out:
            out.write(data)
    return jsonify({"ok": True, "filename": filename, "gcs": gcs_enabled()})


@app.delete("/api/infobox/admin/machine/<int:machine_id>/media/<path:filename>")
def admin_machine_media_delete(machine_id: int, filename: str):
    if not _admin_logged_in():
        return jsonify({"error": "No autorizado"}), 401
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED_EXT:
        return jsonify({"error": "Tipo no permitido"}), 400
    if gcs_enabled():
        ok = gcs_delete(machine_id, filename)
        if not ok:
            return jsonify({"error": "Error al eliminar de GCS"}), 500
    else:
        folder = ensure_machine_media_folder(machine_id)
        path = os.path.join(folder, filename)
        if os.path.exists(path):
            os.remove(path)
    return jsonify({"ok": True})


# =========================
# INFOBOX TIMING CONFIG
# =========================

def _ensure_infobox_config_table():
    try:
        with get_db_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
                IF NOT EXISTS (SELECT 1 FROM sys.tables t
                               JOIN sys.schemas s ON t.schema_id=s.schema_id
                               WHERE s.name='Administracion' AND t.name='InfoboxConfig')
                CREATE TABLE Administracion.InfoboxConfig (
                    clave   NVARCHAR(100) NOT NULL PRIMARY KEY,
                    valor   NVARCHAR(500) NOT NULL
                )
            """)
            conn.commit()
    except Exception:
        pass

def _get_infobox_timing():
    defaults = {"machineRotateSec": 60, "mediaRotateSec": 25}
    try:
        with get_db_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT clave, valor FROM Administracion.InfoboxConfig WHERE clave IN ('machineRotateSec','mediaRotateSec')")
            rows = cur.fetchall()
            for row in rows:
                try:
                    defaults[row[0]] = int(row[1])
                except Exception:
                    pass
    except Exception:
        pass
    return defaults

@app.get("/api/infobox/timing")
def infobox_timing_public():
    return jsonify(_get_infobox_timing())

@app.get("/api/reload-token")
def get_reload_token():
    """Endpoint público — los clientes lo consultan cada 5 s para detectar recarga forzada."""
    return jsonify({"token": _reload_token})


@app.post("/api/admin/force-reload")
def force_reload():
    """Panel admin → fuerza recarga en todos los clientes conectados."""
    if not _admin_logged_in():
        return jsonify({"error": "No autorizado"}), 401
    global _reload_token
    _reload_token = int(time.time())
    return jsonify({"ok": True, "token": _reload_token})


@app.get("/api/infobox/admin/timing")
def infobox_admin_get_timing():
    if not _admin_logged_in():
        return jsonify({"error": "No autorizado"}), 401
    return jsonify(_get_infobox_timing())

@app.post("/api/infobox/admin/timing")
def infobox_admin_save_timing():
    if not _admin_logged_in():
        return jsonify({"error": "No autorizado"}), 401
    data = request.get_json(force=True) or {}
    try:
        machine_sec = max(5, int(data.get("machineRotateSec", 60)))
        media_sec   = max(5, int(data.get("mediaRotateSec", 25)))
        with get_db_connection() as conn:
            cur = conn.cursor()
            _ensure_infobox_config_table()
            for clave, valor in [("machineRotateSec", machine_sec), ("mediaRotateSec", media_sec)]:
                cur.execute("""
                    IF EXISTS (SELECT 1 FROM Administracion.InfoboxConfig WHERE clave=?)
                        UPDATE Administracion.InfoboxConfig SET valor=? WHERE clave=?
                    ELSE
                        INSERT INTO Administracion.InfoboxConfig (clave,valor) VALUES (?,?)
                """, (clave, str(valor), clave, clave, str(valor)))
            conn.commit()
        return jsonify({"ok": True, "machineRotateSec": machine_sec, "mediaRotateSec": media_sec})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# =========================
# CONFIG PAGE
# =========================

CONFIG_PASSWORD = "BoxConnect2026"
_MASKED = "**KEPT**"


def _mask(val):
    return _MASKED if val else ""


def _settings_for_display():
    raw = get_raw_settings()
    db = raw.get("db", {})
    ai = raw.get("ai", {})
    ib = raw.get("infobox", {})
    return {
        "db": {
            "server":   db.get("server", ""),
            "database": db.get("database", ""),
            "user":     db.get("user", ""),
            "password": _mask(db.get("password", "")),
        },
        "ai": {
            "api_key":     _mask(ai.get("api_key", "")),
            "model":       ai.get("model", ""),
            "enabled":     ai.get("enabled", ""),
            "interval_sec": ai.get("interval_sec", ""),
        },
        "infobox": {
            "admin_user": ib.get("admin_user", ""),
            "admin_pass": _mask(ib.get("admin_pass", "")),
        },
    }


@app.route("/config")
def config_page():
    if not session.get("config_auth"):
        return redirect(url_for("index"))
    return render_template("config.html")


@app.route("/api/config/login", methods=["POST"])
def config_login():
    data = request.get_json(silent=True) or {}
    if data.get("password") == CONFIG_PASSWORD:
        session["config_auth"] = True
        return jsonify({"ok": True})
    return jsonify({"ok": False, "error": "Contraseña incorrecta"}), 401


@app.route("/api/config/logout", methods=["POST"])
def config_logout():
    session.pop("config_auth", None)
    return jsonify({"ok": True})


@app.route("/api/config/settings", methods=["GET"])
def config_get_settings():
    if not session.get("config_auth"):
        return jsonify({"error": "No autorizado"}), 401
    return jsonify(_settings_for_display())


@app.route("/api/config/save", methods=["POST"])
def config_save_settings():
    if not session.get("config_auth"):
        return jsonify({"error": "No autorizado"}), 401

    data = request.get_json(silent=True) or {}
    raw = get_raw_settings()

    def _merge(section, fields):
        current = raw.get(section, {})
        incoming = data.get(section, {})
        for f in fields:
            if f not in incoming:
                continue
            v = incoming.get(f, "")
            if v != _MASKED:
                current[f] = v
        raw[section] = current

    _merge("db",      ["server", "database", "user", "password"])
    _merge("ai",      ["api_key", "model", "enabled", "interval_sec"])
    _merge("infobox", ["admin_user", "admin_pass"])

    save_settings(raw)
    reload_settings_cache()
    return jsonify({"ok": True})


# =========================
# SSH SOCKS5 TUNNEL
# =========================
#
# Instead of a fixed port-forward, we set up an SSH connection and run
# a tiny SOCKS5 server on localhost that tunnels any host:port through
# the SSH transport via direct-tcpip channels.  This means BOTH the
# Azure SQL Gateway (port 1433) AND any dynamically-redirected backend
# worker (e.g. port 11026) flow through the VM's IP.
#
# We then monkey-patch socket.create_connection so that pytds
# connections to *.database.windows.net are routed through SOCKS5.
# =========================

import socketserver as _socketserver
import struct as _struct
import select as _sel_mod

_SSH_SOCKS5_PORT = 1081
_ssh_client = None

class _SOCKS5Handler(_socketserver.StreamRequestHandler):
    """Minimal SOCKS5 server handler forwarding via SSH direct-tcpip."""

    def handle(self):
        _log = logging.getLogger("dashboard")
        transport = self.server.ssh_transport
        client = self.connection
        chan = None
        # Si el túnel aún no conectó, rechazar con SOCKS5 error
        if transport is None or not transport.is_active():
            try:
                client.recv(512)
                client.sendall(b'\x05\x00')
                client.recv(512)
                client.sendall(b'\x05\x05\x00\x01\x00\x00\x00\x00\x00\x00')
            except Exception:
                pass
            return
        try:
            # ---- auth negotiation ----
            hdr = client.recv(2)
            if len(hdr) < 2:
                return
            nmethods = hdr[1]
            client.recv(nmethods)
            client.sendall(b'\x05\x00')  # no auth required

            # ---- CONNECT request ----
            req = client.recv(4)
            if len(req) < 4:
                return
            atyp = req[3]
            if atyp == 1:       # IPv4
                host = socket.inet_ntoa(client.recv(4))
            elif atyp == 3:     # domain
                length = client.recv(1)[0]
                host = client.recv(length).decode('utf-8', errors='replace')
            elif atyp == 4:     # IPv6
                host = socket.inet_ntop(socket.AF_INET6, client.recv(16))
            else:
                client.sendall(b'\x05\x08\x00\x01\x00\x00\x00\x00\x00\x00')
                return
            port = _struct.unpack('!H', client.recv(2))[0]

            _log.debug(f"SOCKS5 CONNECT → {host}:{port}")

            # ---- open SSH channel ----
            try:
                chan = transport.open_channel(
                    'direct-tcpip', (host, port), ('127.0.0.1', 0)
                )
            except Exception as exc:
                _log.warning(f"SOCKS5 channel open failed: {exc}")
                client.sendall(b'\x05\x05\x00\x01\x00\x00\x00\x00\x00\x00')
                return

            client.sendall(b'\x05\x00\x00\x01\x00\x00\x00\x00\x00\x00')

            # ---- relay data ----
            while True:
                try:
                    r, _, _ = _sel_mod.select([client, chan], [], [], 60)
                except Exception:
                    break
                if not r:
                    break
                if client in r:
                    data = client.recv(65536)
                    if not data:
                        break
                    chan.sendall(data)
                if chan in r:
                    try:
                        data = chan.recv(65536)
                    except Exception:
                        break
                    if not data:
                        break
                    client.sendall(data)
        except Exception as exc:
            _log.debug(f"SOCKS5 handler error: {exc}")
        finally:
            if chan:
                try:
                    chan.close()
                except Exception:
                    pass


class _SOCKS5Server(_socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    allow_reuse_port = True
    daemon_threads = True

    def __init__(self, transport, port):
        self.ssh_transport = transport
        super().__init__(('127.0.0.1', port), _SOCKS5Handler)


# Preserve the original socket.create_connection before patching
_orig_create_conn = socket.create_connection


def _db_create_connection(address, timeout=None, source_address=None, **kw):
    """Route *.database.windows.net connections through the SSH SOCKS5 proxy."""
    host, port = address
    if isinstance(host, str) and host.endswith('.database.windows.net'):
        import socks as _pysocks
        s = _pysocks.socksocket()
        s.set_proxy(_pysocks.SOCKS5, '127.0.0.1', _SSH_SOCKS5_PORT)
        if timeout is not None:
            s.settimeout(timeout)
        s.connect((host, port))
        return s
    return _orig_create_conn(address, timeout, source_address, **kw)


def start_ssh_tunnel():
    """
    Arranca el túnel SSH SOCKS5 en un hilo de background.
    - Aplica el socket patch de inmediato para que pytds sepa que debe usar SOCKS5.
    - El hilo de conexión reintenta indefinidamente hasta lograr conectar.
    - El watchdog detecta caídas y reconecta, actualizando el transport del servidor SOCKS5.
    """
    global _ssh_client
    _log = logging.getLogger("dashboard")

    if os.getenv("USE_SSH_TUNNEL", "").lower() != "true":
        return

    host     = os.getenv("SSH_TUNNEL_HOST", "")
    user     = os.getenv("SSH_TUNNEL_USER", "")
    password = os.getenv("SSH_TUNNEL_PASS", "")

    if not host or not user or not password:
        _log.warning("SSH tunnel: faltan SSH_TUNNEL_HOST / SSH_TUNNEL_USER / SSH_TUNNEL_PASS")
        return

    # Aplicar el socket patch de inmediato; el SOCKS5 rechazará hasta estar listo,
    # pero pytds tiene retry propio así que no hay pérdida de datos.
    socket.create_connection = _db_create_connection
    _log.info("socket.create_connection parcheado para *.database.windows.net → SOCKS5")

    def _connect_ssh():
        """Conecta SSH y devuelve (ssh_client, transport) o lanza excepción."""
        import paramiko as _paramiko
        ssh = _paramiko.SSHClient()
        ssh.set_missing_host_key_policy(_paramiko.AutoAddPolicy())
        ssh.connect(host, port=22, username=user, password=password, timeout=20)
        t = ssh.get_transport()
        t.set_keepalive(10)
        return ssh, t

    def _free_port():
        import subprocess as _sp
        _sp.run(["fuser", "-k", f"{_SSH_SOCKS5_PORT}/tcp"],
                capture_output=True)
        time.sleep(0.5)

    def tunnel_loop():
        import paramiko as _paramiko
        srv = None

        # ── Levantar servidor SOCKS5 (solo una vez) ──────────────────────────
        for attempt in range(3):
            try:
                # Necesitamos un transport inicial para construir el servidor;
                # usamos un transport placeholder None y lo actualizamos después.
                srv = _SOCKS5Server(None, _SSH_SOCKS5_PORT)
                break
            except OSError as e:
                if e.errno == 98 and attempt < 2:
                    _log.warning(f"Puerto {_SSH_SOCKS5_PORT} ocupado, liberando...")
                    _free_port()
                else:
                    _log.error(f"No se pudo bindear puerto SOCKS5: {e}")
                    return

        threading.Thread(target=srv.serve_forever, daemon=True).start()
        _log.info(f"SSH SOCKS5 server escuchando en 127.0.0.1:{_SSH_SOCKS5_PORT}")

        # ── Loop de conexión / reconexión ────────────────────────────────────
        current_transport = None
        while True:
            # Verificar si el transport actual sigue activo
            if current_transport is not None and current_transport.is_active():
                time.sleep(10)
                continue

            if current_transport is not None:
                _log.warning("SSH caído, reconectando...")
            else:
                _log.info(f"Conectando SSH → {host}...")

            for intento in range(999):
                try:
                    ssh, new_transport = _connect_ssh()
                    global _ssh_client
                    _ssh_client = ssh
                    srv.ssh_transport = new_transport   # actualiza el server en caliente
                    current_transport = new_transport
                    _log.info(f"SSH {'reconectado' if intento > 0 else 'conectado'} OK.")
                    break
                except Exception as exc:
                    wait = min(30, 5 * (intento + 1))
                    _log.error(f"SSH intento {intento+1} falló: {exc}. Reintentando en {wait}s...")
                    time.sleep(wait)

    threading.Thread(target=tunnel_loop, daemon=True, name="ssh-tunnel").start()


# =========================
# MAIN
# =========================

if __name__ == "__main__":
    start_ssh_tunnel()
    start_background_updater()
    start_ai_loop()
    from waitress import serve
    serve(app, host="0.0.0.0", port=5000, threads=8)


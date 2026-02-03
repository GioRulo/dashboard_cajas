from flask import Flask, jsonify, render_template
from pymodbus.client import ModbusTcpClient
from pymodbus.exceptions import ConnectionException
import socket
import pyodbc
import time
from datetime import datetime
from dotenv import load_dotenv
load_dotenv()
from config import CONN_STR
import logging
import shutil
import json
logging.getLogger("pymodbus").setLevel(logging.CRITICAL)
import os
import logging
import csv
from logging.handlers import TimedRotatingFileHandler
from flask import send_from_directory, abort, request, session, redirect, url_for

logging.getLogger("pymodbus").setLevel(logging.CRITICAL)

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

app.secret_key = "infobox-secret-ipsl-2026"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

UPLOADS_DIR = os.path.join(BASE_DIR, "uploads")
MACHINES_MEDIA_DIR = os.path.join(UPLOADS_DIR, "machines")

DATA_DIR = os.path.join(BASE_DIR, "data")
TICKER_CSV = os.path.join(DATA_DIR, "ticker.csv")

os.makedirs(MACHINES_MEDIA_DIR, exist_ok=True)
os.makedirs(DATA_DIR, exist_ok=True)

ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".webp", ".mp4"}

import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

CACHE_LOCK = threading.Lock()

DATA_CACHE = {
    "machines": [],          # lista final para /api/data
    "mini": {"maquinas": []},# para /api/mini_dashboard
    "last_update": None,
    "errors": []
}

UPDATE_INTERVAL_SEC = 2.5     # ajusta: 2s, 5s, 10s
MACHINE_LIST_REFRESH_SEC = 60  # refresca lista máquinas cada minuto
MAX_WORKERS = 8               # 4-8 suele ir bien en Windows


# 🔹 Buffers de lecturas por máquina
buffer_maquinas = {}  # {nombre: [{"timestamp": ..., "piezas": ...}, ...]}
ultimo_turno_valido = {}  # 👈 para congelar datos últimos válidos

def get_connection():
    """Devuelve una nueva conexión a la base de datos."""
    # timeout=10 afecta operaciones; el Connection Timeout ideal va en CONN_STR
    return pyodbc.connect(CONN_STR, timeout=10)

def is_machine_online(ip, port=502, timeout=0.4):
    """Verifica si la máquina responde al puerto Modbus antes de leer datos"""
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return True
    except Exception:
        return False

# 🔹 Obtener lista de máquinas
def get_machines_from_db():
    conn = get_connection()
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
            "id": row[0],
            "ip": row[1],
            "nombre": row[2],
            "velocidadMax": float(row[3]) if row[3] is not None else 0.0
        }
        for row in cursor.fetchall()
    ]
    conn.close()
    return machines


# 🔹 Leer tag 40001
def read_speed(ip, timeout=0.8):
    try:
        client = ModbusTcpClient(ip, port=502, timeout=timeout)
        if not client.connect():
            client.close()
            return None
        res = client.read_holding_registers(address=0, count=1)
        client.close()
        if res.isError():
            return None
        return res.registers[0]
    except Exception:
        return None




def get_paro_activo(ip):
    """
    Devuelve el nombre del paro activo actual de la máquina.
    Si no hay paro activo (idTM es NULL), devuelve 'Corriendo'.
    """
    conn = get_connection()
    cursor = conn.cursor()
    query = """
        SELECT 
            PxM.nombreParo
        FROM Produccion.HistorialTurnos HT
        INNER JOIN Administracion.Maquinas M ON HT.idMaquina = M.idMaquina
        LEFT JOIN Produccion.TiemposMuertos TM ON HT.idTM = TM.idTM
        LEFT JOIN Administracion.ParosXMaquina PxM ON TM.idParoXMaquina = PxM.id
        WHERE HT.fechaFin IS NULL 
          AND M.ip = ?
    """
    cursor.execute(query, (ip,))
    row = cursor.fetchone()
    conn.close()

    # Si no hay turno activo o no hay paro activo
    if not row or row[0] is None:
        return "Corriendo"

    # Si existe un paro activo, devolver su nombre
    return row[0]


# 🔹 Consulta turno actual
def get_turno_data(ip):
    conn = get_connection()
    cursor = conn.cursor()
    query = """
        SELECT 
            ISNULL(SUM(HC.cantidadFabricado), 0) AS totalFabricado,
            CAST(DATEADD(SECOND, SUM(DATEDIFF(SECOND,0,HC.tiempoMuerto)), 0) AS time(7)) AS totalMuerto,
            CAST(DATEADD(SECOND, SUM(DATEDIFF(SECOND,0,HC.tiempoProduccion)), 0) AS time(7)) AS totalProduccion,
            CAST(MIN(HC.fechaInicio) AS time(7)) AS horaInicio,
            COUNT(*) AS Cambios,
            ISNULL(SUM(HC.cantidadMerma), 0) AS cantidadMerma
        FROM Produccion.HistorialTurnos HT
        INNER JOIN Produccion.HistorialCorridas HC ON HT.idTurno = HC.idHTurno
        INNER JOIN Administracion.Maquinas M ON HT.idMaquina = M.idMaquina
        WHERE HT.fechaFin IS NULL 
          AND M.ip = ?
        GROUP BY HT.cambiosTrabajos
    """
    cursor.execute(query, (ip,))
    row = cursor.fetchone()
    conn.close()

    # ⚠️ Si no hay datos válidos, devolvemos None
    if not row or all(v is None for v in row):
        return None

    # 🧩 Mapeo ordenado de columnas del query:
    # 0: totalFabricado
    # 1: totalMuerto
    # 2: totalProduccion
    # 3: horaInicio
    # 4: Cambios
    # 5: cantidadMerma
    return {
        "totalFabricado": int(row[0]) if row[0] is not None else 0,
        "totalMuerto": str(row[1]) if row[1] is not None else "00:00:00",
        "totalProduccion": str(row[2]) if row[2] is not None else "00:00:00",
        "HoraInicio": str(row[3]) if row[3] is not None else "00:00:00",
        "Cambios": int(row[4]) if row[4] is not None else 0,
        "totalMerma": int(row[5]) if row[5] is not None else 0
    }





def get_avance_real(ip):
    
    conn = get_connection()
    cursor = conn.cursor()
    query = """
        SELECT TOP 1 
            HC.idCorrida,
            HC.cantidadPedido,
            HC.cantidadFabricado
        FROM Produccion.HistorialCorridas HC
        INNER JOIN Administracion.TurnosXMaquina TxM ON HC.idTurnoXMaquina = TxM.id
        INNER JOIN Administracion.Maquinas M ON TxM.idMaquina = M.idMaquina
        WHERE M.ip = ? AND HC.fechaFin IS NULL
        ORDER BY HC.idCorrida DESC
    """
    cursor.execute(query, (ip,))
    row = cursor.fetchone()
    conn.close()

    if not row or row[1] == 0:
        return 0  # Sin avance si no hay pedido o no hay corrida activa

    cantidadFabricada = row[2] if row[2] else 0
    cantidadPedido = row[1]

    avance = round(cantidadFabricada / cantidadPedido * 100, 1)
    return avance
    
    
def get_avance_teorico(ip, turno_data=None):
    from datetime import datetime, date, timedelta

    conn = get_connection()
    cursor = conn.cursor()

    query = """
    SELECT TOP 1
        M.piezasPorMin,
        SL.horasTurno
    FROM Administracion.Maquinas M
    INNER JOIN Administracion.SemanaLaboral SL ON M.idMaquina = SL.idMaquina
    WHERE M.ip = ?
      AND SL.dia = (DATEPART(WEEKDAY, GETDATE()) + @@DATEFIRST - 2) % 7 + 1
    """
    cursor.execute(query, (ip,))
    row = cursor.fetchone()
    conn.close()

    if not row:
        return 0

    piezasPorMin = float(row[0])
    horasTurno = float(row[1])

    # 🔹 Usar turno_data si ya lo traemos (evita query extra)
    turno = turno_data if turno_data is not None else get_turno_data(ip)

    if not turno or "HoraInicio" not in turno or turno["HoraInicio"] == "00:00:00":
        return 0

    hora_inicio_str = turno["HoraInicio"]
    hora_inicio_time = datetime.strptime(hora_inicio_str.split(".")[0], "%H:%M:%S").time()
    ahora = datetime.now()

    if hora_inicio_time > ahora.time():
        hora_inicio_dt = datetime.combine(date.today() - timedelta(days=1), hora_inicio_time)
    else:
        hora_inicio_dt = datetime.combine(date.today(), hora_inicio_time)

    minutos_transcurridos = max(0, (ahora - hora_inicio_dt).total_seconds() / 60)

    total_teorico = piezasPorMin * horasTurno * 60
    piezas_teoricas_ahora = piezasPorMin * minutos_transcurridos

    return round(min(piezas_teoricas_ahora / total_teorico * 100, 100), 1) if total_teorico > 0 else 0



# 🔹 Avance real del turno
def get_avance_real_turno(ip, turno_data=None):
    from datetime import datetime, date, timedelta

    conn = get_connection()
    cursor = conn.cursor()

    query = """
    SELECT TOP 1
        M.piezasPorMin,
        SL.horasTurno
    FROM Administracion.Maquinas M
    INNER JOIN Administracion.SemanaLaboral SL ON M.idMaquina = SL.idMaquina
    WHERE M.ip = ?
      AND SL.dia = (DATEPART(WEEKDAY, GETDATE()) + @@DATEFIRST - 2) % 7 + 1
    """
    cursor.execute(query, (ip,))
    row = cursor.fetchone()
    conn.close()

    if not row:
        return 0

    piezas_por_min = float(row[0])
    horas_turno = float(row[1])
    total_teorico_turno = piezas_por_min * horas_turno * 60

    turno = turno_data if turno_data is not None else get_turno_data(ip)
    if not turno or turno.get("HoraInicio") == "00:00:00":
        return 0

    # OJO: realmente aquí no necesitas hora inicio para el % del turno completo,
    # pero lo conservamos porque tu lógica lo usa en otros lados.
    total_fabricado = float(turno.get("totalFabricado", 0))
    return round((total_fabricado / total_teorico_turno) * 100, 1) if total_teorico_turno > 0 else 0


def get_pzas_por_golpe(ip):
    """
    Calcula el pzaGolpe promedio ponderado del turno actual.
    Si solo hay una corrida activa, devuelve su pzaGolpe.
    Si no hay datos, devuelve 1.
    """
    conn = get_connection()
    cursor = conn.cursor()
    query = """
        SELECT 
            CAST(
                SUM(CAST(DATEDIFF(SECOND, 0, HC.tiempoProduccion) AS FLOAT) * HC.pzaGolpe)
                / NULLIF(SUM(CAST(DATEDIFF(SECOND, 0, HC.tiempoProduccion) AS FLOAT)), 0)
            AS FLOAT) AS pzaGolpePromedio
        FROM Produccion.HistorialCorridas HC
        INNER JOIN Produccion.HistorialTurnos HT ON HC.idHTurno = HT.idTurno
        INNER JOIN Administracion.Maquinas M ON HT.idMaquina = M.idMaquina
        WHERE M.ip = ?
          AND HT.fechaFin IS NULL
    """
    cursor.execute(query, (ip,))
    row = cursor.fetchone()
    conn.close()

    if not row or row[0] is None:
        return 1  # default si no hay dato
    return round(row[0], 2)



# ------------------------
# 📊 Helpers OEE
# ------------------------

def calcular_oee(turno, velocidad_max, piezas_por_golpe=1, tiempo_autorizado_cambio=0):
    """
    Calcula el OEE del turno completo.
    Ajusta disponibilidad restando tiempos muertos autorizados por cambios.
    Incluye ajuste dinámico de piezas por golpe.
    """

    if not turno or turno["totalFabricado"] == 0:
        return {"Disponibilidad": 0, "Rendimiento": 0, "Calidad": 0, "OEE": 0}

    # 🔹 Conversión a segundos
    def to_seconds(t):
        if isinstance(t, str):
            try:
                h, m, s = map(int, t.split(":"))
                return h * 3600 + m * 60 + s
            except:
                return 0
        return 0

    tiempo_muerto = to_seconds(turno.get("totalMuerto", "00:00:00"))
    tiempo_produccion = to_seconds(turno.get("totalProduccion", "00:00:00"))
    tiempo_total = tiempo_muerto + tiempo_produccion
    cambios = int(turno.get("Cambios", 0))

    # 🚫 Evitar divisiones entre cero
    if tiempo_total == 0 or velocidad_max == 0:
        return {"Disponibilidad": 0, "Rendimiento": 0, "Calidad": 0, "OEE": 0}

    # 🔸 Ajuste de tiempos muertos autorizados
    if tiempo_autorizado_cambio > 0 and cambios > 0:
        autorizado_segundos = cambios * tiempo_autorizado_cambio * 60
        autorizado_segundos = min(autorizado_segundos, tiempo_muerto)
        tiempo_muerto -= autorizado_segundos
        tiempo_produccion += autorizado_segundos

    # 🔸 DISPONIBILIDAD
    disponibilidad = tiempo_produccion / tiempo_total

    # 🔸 RENDIMIENTO (ajustado por piezas por golpe)
    if tiempo_produccion > 0 and velocidad_max > 0:
        # la velocidad_max está en piezas/hora base (por 1 golpe)
        # por tanto multiplicamos por piezas_por_golpe
        velocidad_real_hora = velocidad_max * piezas_por_golpe
        tiempo_ciclo_ideal = 3600 / velocidad_real_hora
        rendimiento = min((tiempo_ciclo_ideal * int(turno["totalFabricado"])) / tiempo_produccion, 1)
    else:
        rendimiento = 0

    # 🔸 CALIDAD
    fabricado = int(turno.get("totalFabricado", 0))
    merma = int(turno.get("totalMerma", 0)) if turno.get("totalMerma") else 0
    calidad = ((fabricado - merma) / fabricado) if fabricado > 0 else 0

    # 🔸 OEE FINAL
    oee = disponibilidad * rendimiento * calidad

    return {
        "Disponibilidad": round(disponibilidad * 100, 2),
        "Rendimiento": round(rendimiento * 100, 2),
        "Calidad": round(calidad * 100, 2),
        "OEE": round(oee * 100, 2)
    }


def prepare_machine_data(m, now=None):
    """
    Devuelve todos los datos calculados de la máquina,
    lista para ser consumida por cualquier API.
    """
    if now is None:
        now = datetime.now()

    machine_id = m["id"]

    # 🔥 Prueba de vida por lectura real
    current_piezas = read_speed(m["ip"], timeout=0.8)
    if current_piezas is None:
        return {"id": machine_id, "nombre": m["nombre"], "apagada": True}

    # 📦 Datos de turno actual
    turno = get_turno_data(m["ip"])

    if turno is None:
        if machine_id in ultimo_turno_valido and (now - ultimo_turno_valido[machine_id][1]).total_seconds() < 120:
            turno = ultimo_turno_valido[machine_id][0]
        else:
            return {
                "id": machine_id,
                "nombre": m["nombre"],
                "estado": "SIN TRABAJO CARGADO"
            }
    else:
        ultimo_turno_valido[machine_id] = (turno, now)

    # 📊 Buffer de velocidad
    if machine_id not in buffer_maquinas:
        buffer_maquinas[machine_id] = []

    buffer_maquinas[machine_id].append({"timestamp": now, "piezas": current_piezas})
    if len(buffer_maquinas[machine_id]) > 50:
        buffer_maquinas[machine_id].pop(0)

    # ⚙️ Calcular velocidad
    buf = buffer_maquinas[machine_id]
    velocidad_piezas_hora = 0
    estado = "Parada"

    if len(buf) >= 2:
        diffs = []
        for i in range(1, len(buf)):
            dt = (buf[i]["timestamp"] - buf[i-1]["timestamp"]).total_seconds()
            dp = buf[i]["piezas"] - buf[i-1]["piezas"]
            if dt > 0:
                diffs.append(dp / dt * 3600)

        if diffs:
            velocidad_piezas_hora = round(sum(diffs) / len(diffs), 0)

        if (buf[-1]["timestamp"] - buf[-2]["timestamp"]).total_seconds() <= 20 and buf[-1]["piezas"] > buf[-2]["piezas"]:
            estado = "Corriendo"
        else:
            estado = get_paro_activo(m["ip"])
            velocidad_piezas_hora = 0

    avance_real = get_avance_real(m["ip"])
    avance_teorico = get_avance_teorico(m["ip"], turno_data=turno)
    avance_real_turno = get_avance_real_turno(m["ip"], turno_data=turno)

    pzas_golpe = get_pzas_por_golpe(m["ip"])

    oee = calcular_oee(
        turno,
        m.get("velocidadMax", 0),
        piezas_por_golpe=pzas_golpe,
        tiempo_autorizado_cambio=16
    )

    return {
        "id": machine_id,
        "nombre": m["nombre"],
        "cantidad": f"{int(turno['totalFabricado']):,}",
        "Trabajos": turno["Cambios"],
        "horaInicio": turno["HoraInicio"],
        "tiempoMuerto": turno["totalMuerto"],
        "estado": estado,
        "velocidadPiezasPorHora": f"{int(velocidad_piezas_hora):,}",
        "avanceReal": avance_real,
        "avanceTeorico": avance_teorico,
        "avanceRealTurno": avance_real_turno,
        "oee": oee["OEE"],
        "disponibilidad": oee["Disponibilidad"],
        "rendimiento": oee["Rendimiento"],
        "calidad": oee["Calidad"],
        "pzaGolpe": pzas_golpe,
        "apagada": False
    }


def build_mini_from_machine_data(d):
    # d es el dict final de prepare_machine_data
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
    # mapea campos ya calculados
    return {
        "id": d["id"],
        "nombre": d["nombre"],
        "metros": int(str(d.get("cantidad", "0")).replace(",", "")),
        "oee": d.get("oee", 0),
        "estado": d.get("estado", ""),
        "tm": d.get("tiempoMuerto", "00:00:00"),
        "avance_real": d.get("avanceReal", 0)
    }


def update_all_data_loop():
    last_machine_refresh = 0
    machines = []

    while True:
        start = time.time()
        errs = []

        try:
            # refrescar lista máquinas cada N segundos (no en cada ciclo)
            if (time.time() - last_machine_refresh) > MACHINE_LIST_REFRESH_SEC or not machines:
                try:
                    machines = get_machines_from_db()
                    last_machine_refresh = time.time()
                except Exception as e:
                    errs.append(f"get_machines_from_db: {e}")
                    machines = []

            results_by_id = {}

            if machines:
                now = datetime.now()
                with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
                    futs = {ex.submit(prepare_machine_data, m, now): m for m in machines}
                    for fut in as_completed(futs):
                        m = futs[fut]
                        try:
                            results_by_id[m["id"]] = fut.result()
                        except Exception as e:
                            errs.append(f"machine {m.get('ip')} {m.get('nombre')}: {e}")
                            results_by_id[m["id"]] = {
                                "id": m["id"],
                                "nombre": m["nombre"],
                                "apagada": True
                            }

            results = [
                results_by_id.get(
                    m["id"],
                    {"id": m["id"], "nombre": m["nombre"], "apagada": True}
                )
                for m in machines
            ]

            mini = {"maquinas": [build_mini_from_machine_data(d) for d in results]}

        except Exception as e:
            log.exception("Worker crash (ciclo)")
            errs.append(f"worker crash: {e}")
            results = []
            mini = {"maquinas": []}

        latency_ms = round((time.time() - start) * 1000, 2)

        with CACHE_LOCK:
            DATA_CACHE["machines"] = results
            DATA_CACHE["mini"] = mini
            DATA_CACHE["last_update"] = datetime.now().isoformat()
            DATA_CACHE["last_update_ts"] = time.time()
            DATA_CACHE["last_latency_ms"] = latency_ms
            DATA_CACHE["errors"] = errs[-10:]  # 🔥 últimos 10

        log.info(f"Ciclo | machines={len(machines)} | latency_ms={latency_ms} | errs={len(errs)}")
        for e in errs[-3:]:
            log.warning(f"Worker err: {e}")

        elapsed = time.time() - start
        sleep_for = max(0.1, UPDATE_INTERVAL_SEC - elapsed)
        time.sleep(sleep_for)



def start_background_updater():
    log.info("Iniciando worker de actualización en background...")
    t = threading.Thread(target=update_all_data_loop, daemon=True)
    t.start()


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

def _ensure_ticker_file():
    os.makedirs(os.path.dirname(TICKER_CSV), exist_ok=True)
    if not os.path.exists(TICKER_CSV):
        with open(TICKER_CSV, "w", newline="", encoding="utf-8") as f:
            f.write("mensaje,duracion,activo,importancia\n")

def _read_ticker_all():
    _ensure_ticker_file()
    items = []

    with open(TICKER_CSV, "r", newline="", encoding="utf-8-sig") as f:
        sample = f.read(4096)
        f.seek(0)

        # detectar delimitador
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;")
        except Exception:
            class SimpleDialect(csv.excel):
                delimiter = ","
            dialect = SimpleDialect()

        reader = csv.DictReader(f, dialect=dialect)

        for row in reader:
            msg = (row.get("mensaje") or "").strip()

            # activo
            activo_raw = str(row.get("activo", "1")).strip().lower()
            activo = 1 if activo_raw in ("1","true","si","yes","y") else 0

            # duración
            try:
                dur = int(str(row.get("duracion", "6")).strip())
            except Exception:
                dur = 6
            dur = max(2, dur)

            # importancia
            imp = (row.get("importancia") or "baja").strip().lower()
            if imp not in ("baja","media","alta"):
                imp = "baja"

            # si no hay mensaje, ignorar
            if not msg:
                continue

            items.append({
                "mensaje": msg,
                "duracion": dur,
                "activo": activo,
                "importancia": imp
            })

    return items

def _write_ticker_all(items):
    _ensure_ticker_file()

    # backup con timestamp
    try:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        bak = TICKER_CSV + f".bak_{ts}"
        shutil.copy2(TICKER_CSV, bak)
    except Exception:
        pass

    # escribir a temp y luego swap (más seguro)
    tmp = TICKER_CSV + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["mensaje","duracion","activo","importancia"])
        for it in items:
            msg = str(it.get("mensaje","")).strip()
            if not msg:
                continue

            try:
                dur = int(it.get("duracion", 6))
            except Exception:
                dur = 6
            dur = max(2, dur)

            activo = it.get("activo", 1)
            activo = 1 if str(activo).strip().lower() in ("1","true","si","yes","y") else 0

            imp = str(it.get("importancia","baja")).strip().lower()
            if imp not in ("baja","media","alta"):
                imp = "baja"

            w.writerow([msg, dur, activo, imp])

    os.replace(tmp, TICKER_CSV)


def _admin_logged_in():
    return session.get("infobox_admin") is True

def _require_admin():
    if not _admin_logged_in():
        return redirect(url_for("infobox_admin_login"))
    return None


# Página principal: todas las máquinas en tarjetas
@app.route("/")
def index():
    return render_template("index.html")


# Página de inicio tipo dashboard (lista de enlaces a cada máquina)
@app.route("/maquinas")
def lista_maquinas():
    machines = get_machines_from_db()
    return render_template("dashboard.html", machines=machines)


# Página individual de una máquina
@app.route("/mach<int:machine_id>")
def maquina(machine_id):
    machines = get_machines_from_db()
    machine = None
    if 0 < machine_id <= len(machines):
        machine = machines[machine_id - 1]  # porque loop.index empieza en 1
    if not machine:
        return "Máquina no encontrada", 404
    return render_template("maquina.html", machine=machine)


# API general: devuelve todas las máquinas (desde cache)
@app.route("/api/data")
def api_data():
    with CACHE_LOCK:
        return jsonify(DATA_CACHE["machines"])


# API individual: devuelve solo una máquina (desde cache)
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


@app.route("/api/status")
def api_status():
    with CACHE_LOCK:
        last_ts = DATA_CACHE.get("last_update_ts")
        age_s = None if not last_ts else round(time.time() - last_ts, 2)

        machines_count = len(DATA_CACHE.get("machines") or [])
        last_latency_ms = DATA_CACHE.get("last_latency_ms")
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
        "last_update_iso": DATA_CACHE.get("last_update")
    })


# Lista de máquinas para InfoBox (y crea carpetas)
@app.route("/api/machines")
def api_machines():
    machines = get_machines_from_db()
    for m in machines:
        ensure_machine_media_folder(m["id"])
    return jsonify({"machines": machines})


# Servir media local
@app.get("/media/machines/<int:machine_id>/<path:filename>")
def serve_machine_media(machine_id: int, filename: str):
    folder = ensure_machine_media_folder(machine_id)
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED_EXT:
        abort(404)
    return send_from_directory(folder, filename)


# API: listar media por máquina
@app.get("/api/infobox/machine/<int:machine_id>/media")
def infobox_machine_media(machine_id: int):
    folder = ensure_machine_media_folder(machine_id)

    files = []
    for name in sorted(os.listdir(folder)):
        ext = os.path.splitext(name)[1].lower()
        if ext in ALLOWED_EXT:
            files.append({
                "name": name,
                "url": f"/media/machines/{machine_id}/{name}",
                "type": "video" if ext == ".mp4" else "image"
            })
    return jsonify({"machine_id": machine_id, "files": files})


# API ticker público (solo activos)
@app.get("/api/infobox/ticker")
def infobox_ticker():
    if not os.path.exists(TICKER_CSV):
        os.makedirs(os.path.dirname(TICKER_CSV), exist_ok=True)
        with open(TICKER_CSV, "w", newline="", encoding="utf-8") as f:
            f.write("mensaje,duracion,activo,importancia\n")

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
            activo_raw = str(row.get("activo", "1")).strip().lower()
            activo = activo_raw in ("1", "true", "si", "yes", "y")
            if not activo:
                continue

            msg = (row.get("mensaje") or "").strip()
            if not msg:
                continue

            try:
                dur = int(str(row.get("duracion", "")).strip())
            except Exception:
                dur = 6

            imp = (row.get("importancia") or "baja").strip().lower()
            if imp not in ("baja", "media", "alta"):
                imp = "baja"

            items.append({
                "mensaje": msg,
                "duracion": max(2, dur),
                "importancia": imp
            })

    return jsonify({"items": items})


# Página InfoBox
@app.route("/infobox")
def infobox():
    return render_template("infobox.html")


# =========================
#   ADMIN: LOGIN ESTÁTICO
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


# =========================
#   ADMIN API (SESION)
# =========================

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



if __name__ == "__main__":
    start_background_updater()
    app.run(host="0.0.0.0", port=8083, debug=True)


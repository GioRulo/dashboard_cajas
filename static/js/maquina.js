let __lastAiText = "";
let __lastAiTs = "";

async function loadStatus() {
  try {
    const res = await fetch("/api/status", { cache: "no-store" });
    const s = await res.json();

    const dot = document.getElementById("sysDot");
    if (!dot) return;

    dot.className = "sys-dot " + (s.semaforo || "").toLowerCase();

    const age = (s.cache_age_seconds ?? "--");
    const lat = (s.last_update_latency_ms ?? "--");
    const n = (s.machines_count ?? "--");
    dot.title = `${s.semaforo} · cache ${age}s · latency ${lat}ms · máquinas ${n} · ${s.reason || ""}`;
  } catch (e) {
    const dot = document.getElementById("sysDot");
    if (dot) {
      dot.className = "sys-dot gris";
      dot.title = "GRIS · no se pudo leer /api/status";
    }
  }
}

async function loadMachineData() {
  try {
    const res = await fetch(`/api/machine/${machineId}`, { cache: "no-store" });
    const m = await res.json();

    const estadoDiv = document.getElementById("estado");
    if (estadoDiv) {
      estadoDiv.className = "estado";
      if (m.estado === "Corriendo") {
        estadoDiv.textContent = "CORRIENDO";
        estadoDiv.classList.add("corriendo");
      } else {
        estadoDiv.textContent = (m.estado || "").toUpperCase();
        estadoDiv.classList.add("parada");
      }
    }

    // =========================
    // KPI PRINCIPAL
    // =========================
    const cumplimiento = Number(m.cumplimientoVelocidad ?? 0);
    const cumplimientoCap = Math.max(0, Math.min(cumplimiento, 120));

    const cumplimientoValue = document.getElementById("cumplimientoValue");
    if (cumplimientoValue) {
      cumplimientoValue.textContent = `${cumplimiento.toFixed(1)}%`;
    }

    const heroProgress = document.getElementById("heroProgress");
    if (heroProgress) {
      heroProgress.style.strokeDasharray = `${cumplimientoCap}, 120`;
    }

    const cumplimientoBar = document.getElementById("cumplimientoBar");
    if (cumplimientoBar) {
      cumplimientoBar.style.width = `${Math.min(cumplimientoCap, 100)}%`;
    }

    // Colores según cumplimiento
    let cumplimientoColor = "#D9B300";
    if (cumplimiento < 90) {
      cumplimientoColor = "#FF3B30";
    } else if (cumplimiento < 100) {
      cumplimientoColor = "#D9B300";
    } else {
      cumplimientoColor = "#00FF66";
    }

    if (heroProgress) {
      heroProgress.style.stroke = cumplimientoColor;
    }
    if (cumplimientoBar) {
      cumplimientoBar.style.background = cumplimientoColor;
    }

    // =========================
    // HERO METRICS
    // =========================
    const velocidadEl = document.getElementById("velocidad");
    if (velocidadEl) velocidadEl.textContent = m.velocidadPiezasPorHora || "0";

    const velocidadPromedioCorridaEl = document.getElementById("velocidadPromedioCorrida");
    if (velocidadPromedioCorridaEl) {
      velocidadPromedioCorridaEl.textContent = m.velocidadPromedioCorrida || "0";
    }

    const velocidadObjetivoEl = document.getElementById("velocidadObjetivo");
    if (velocidadObjetivoEl) {
      velocidadObjetivoEl.textContent = m.velocidadObjetivo || "0";
    }

    // =========================
    // PANEL CORRIDA
    // =========================
    const partActualEl = document.getElementById("partActual");
    if (partActualEl) partActualEl.textContent = m.partActual || "--";

    const cantidadEl = document.getElementById("cantidad");
    if (cantidadEl) cantidadEl.textContent = m.cantidad || "0";

    const cantidadTurnoEl = document.getElementById("cantidadTurno");
    if (cantidadTurnoEl) cantidadTurnoEl.textContent = m.cantidadTurno || "0";

    const horaInicioEl = document.getElementById("horaInicio");
    if (horaInicioEl) horaInicioEl.textContent = m.horaInicio || "00:00:00";

    const velocidadActualCardEl = document.getElementById("velocidadActualCard");
    if (velocidadActualCardEl) {
      velocidadActualCardEl.textContent = m.velocidadPiezasPorHora || "0";
    }

    const velPromCardEl = document.getElementById("velPromCard");
    if (velPromCardEl) {
      velPromCardEl.textContent = m.velocidadPromedioCorrida || "0";
    }

    const velObjetivoCardEl = document.getElementById("velObjetivoCard");
    if (velObjetivoCardEl) {
      velObjetivoCardEl.textContent = m.velocidadObjetivo || "0";
    }

    const muestrasObjetivoEl = document.getElementById("muestrasObjetivo");
    if (muestrasObjetivoEl) {
      muestrasObjetivoEl.textContent = m.muestrasObjetivo ?? 0;
    }

    const criterioObjetivoEl = document.getElementById("criterioObjetivo");
    if (criterioObjetivoEl) {
      criterioObjetivoEl.textContent = m.criterioObjetivo || "N/A";
    }

    // =========================
    // AVANCES
    // =========================
    const avanceRealLabel = document.getElementById("avanceRealLabel");
    if (avanceRealLabel) avanceRealLabel.textContent = m.avanceReal ?? 0;

    const avanceRealBar = document.getElementById("avanceReal");
    if (avanceRealBar) avanceRealBar.style.width = `${m.avanceReal ?? 0}%`;

    const avanceTeoricoLabel = document.getElementById("avanceTeoricoLabel");
    if (avanceTeoricoLabel) avanceTeoricoLabel.textContent = m.avanceTeorico ?? 0;

    const avanceTeoricoBar = document.getElementById("avanceTeorico");
    if (avanceTeoricoBar) avanceTeoricoBar.style.width = `${m.avanceTeorico ?? 0}%`;

    const avanceTurnoLabel = document.getElementById("avanceTurnoLabel");
    if (avanceTurnoLabel) avanceTurnoLabel.textContent = m.avanceRealTurno ?? 0;

    const avanceTurnoBar = document.getElementById("avanceTurno");
    if (avanceTurnoBar) avanceTurnoBar.style.width = `${m.avanceRealTurno ?? 0}%`;

    // =========================
    // TIEMPO MUERTO
    // =========================
    const tiempoMuertoEl = document.getElementById("tiempoMuerto");
    if (tiempoMuertoEl) tiempoMuertoEl.textContent = m.tiempoMuerto || "00:00:00";

    // =========================
    // OEE
    // =========================
    const oeeValue = document.getElementById("oeeValue");
    if (oeeValue) oeeValue.textContent = `${m.oee ?? 0}%`;

    const oeeCircle = document.getElementById("oeeCircle");
    if (oeeCircle) oeeCircle.style.strokeDasharray = `${m.oee ?? 0}, 100`;

    // =========================
    // KPIS TURNO
    // =========================
    const disponibilidadEl = document.getElementById("disponibilidad");
    if (disponibilidadEl) disponibilidadEl.textContent = `${m.disponibilidad ?? 0}%`;

    const rendimientoEl = document.getElementById("rendimiento");
    if (rendimientoEl) rendimientoEl.textContent = `${m.rendimiento ?? 0}%`;

    const calidadEl = document.getElementById("calidad");
    if (calidadEl) calidadEl.textContent = `${m.calidad ?? 0}%`;

  } catch (err) {
    console.error("Error al cargar datos de la máquina:", err);
  }
}

async function loadAiTicker() {
  try {
    const res = await fetch(`/api/ai/machine/${machineId}`, { cache: "no-store" });
    const data = await res.json();

    const wrap = document.getElementById("aiTickerWrap");
    const textEl = document.getElementById("aiTickerText");
    if (!wrap || !textEl) return;

    if (!data.enabled) {
      wrap.style.display = "none";
      return;
    }

    wrap.style.display = "flex";

    const txt = (data.text || "").trim();
    const ts = (data.ts || "").trim();
    const nextText = txt ? txt : "IA: sin mensaje aún...";

    if (nextText === __lastAiText && ts === __lastAiTs) {
      return;
    }

    __lastAiText = nextText;
    __lastAiTs = ts;

    textEl.textContent = nextText;

    requestAnimationFrame(() => {
      const viewport = wrap.querySelector(".ai-ticker-viewport");
      if (!viewport) return;

      const vw = viewport.clientWidth;
      const tw = textEl.scrollWidth;

      const start = vw;
      const end = -tw - 220;

      const pxPerSec = 80;
      const durationRaw = (vw + tw) / pxPerSec;

      const minSec = 18;
      const maxSec = 70;
      const durationSec = Math.min(maxSec, Math.max(minSec, durationRaw));

      textEl.style.setProperty("--start", start + "px");
      textEl.style.setProperty("--end", end + "px");
      textEl.style.animationDuration = durationSec + "s";

      textEl.classList.remove("ai-animate");
      void textEl.offsetWidth;
      textEl.classList.add("ai-animate");
    });

  } catch (e) {
    const wrap = document.getElementById("aiTickerWrap");
    if (wrap) wrap.style.display = "none";
  }
}

// Cargas iniciales
loadMachineData();
loadStatus();
loadAiTicker();

// Intervalos
setInterval(loadMachineData, 3000);
setInterval(loadStatus, 2000);
setInterval(loadAiTicker, 10000);
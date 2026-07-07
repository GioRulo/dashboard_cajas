let __lastAiText = "";
let __lastAiTs = "";

// ── 30-min trend history ───────────────────────────────
const _trendHistory = [];

// ── Formatea segundos → "HH:MM:SS" ─────────────────────
function hhmmss(totalSec) {
  const s = Math.round(Math.abs(totalSec || 0));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  return [h, m, sec].map(n => String(n).padStart(2, "0")).join(":");
}

function setTrendArrow(id, current, past, invertGood) {
  const el = document.getElementById(id);
  if (!el) return;

  const hide = () => { el.textContent = ""; el.style.display = "none"; };
  el.style.display = "";

  if (past === null || past === undefined) { hide(); return; }
  if (current === 0 && past === 0)         { hide(); return; }

  if (isNaN(current) || isNaN(past) || !isFinite(current) || !isFinite(past)) { hide(); return; }

  let pct;
  if (past === 0) {
    pct = current > 0 ? 100 : -100;
  } else {
    pct = ((current - past) / Math.abs(past)) * 100;
  }

  if (isNaN(pct) || !isFinite(pct)) { hide(); return; }

  const absPct = Math.abs(pct);
  if (absPct < 0.05) { el.textContent = "→ 0%"; el.className = "trend-arrow trend-neutral"; return; }

  const pctText = absPct < 10 ? absPct.toFixed(1) : Math.round(absPct).toString();
  const isUp    = pct > 0;
  const isGood  = invertGood ? !isUp : isUp;

  el.textContent = `${isUp ? "▲" : "▼"} ${pctText}%`;
  el.className   = `trend-arrow ${isGood ? "trend-up" : "trend-down"}`;
}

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
    // KPI PRINCIPAL — velocidad y cumplimiento
    // Cuando hay datos P75 (muestrasP75 > 0) se usa velNetaP75 como objetivo
    // y cumplimientoNeto como porcentaje. Fallback al modo anterior.
    // =========================
    const muestrasP75 = Number(m.muestrasP75 ?? 0);
    const tieneP75    = muestrasP75 > 0;

    // Sin trabajo cargado / sin datos de cumplimiento → estado neutro (dorado)
    const sinDatosCumpl = (m.cumplimientoNeto == null) && (m.cumplimientoVelocidad == null);

    const cumplimiento = tieneP75
      ? Number(m.cumplimientoNeto ?? 0)
      : Number(m.cumplimientoVelocidad ?? 0);
    const cumplimientoCap = Math.max(0, Math.min(cumplimiento, 120));

    const cumplimientoValue = document.getElementById("cumplimientoValue");
    if (cumplimientoValue) {
      cumplimientoValue.textContent = sinDatosCumpl ? "--" : `${cumplimiento.toFixed(1)}%`;
    }

    // Velocidad necesaria para superar P75 en 5%
    const velNecRow = document.getElementById("velNecesariaRow");
    const velNecVal = document.getElementById("velNecesariaValue");
    if (velNecRow && velNecVal) {
      const fmt = m.velNecesariaFmt || "";
      const alcanzable = m.velNecAlcanzable === true;
      if (tieneP75 && fmt && fmt !== "--" && fmt !== "N/A") {
        velNecRow.style.display = "flex";
        velNecVal.textContent = fmt;
        velNecVal.className = "vel-necesaria-value";
        velNecVal.classList.add(alcanzable ? "alcanzable" : "inalcanzable");
      } else {
        velNecRow.style.display = "none";
      }
    }

    const cumplimientoBar = document.getElementById("cumplimientoBar");
    if (cumplimientoBar) {
      cumplimientoBar.style.width = `${Math.min(cumplimientoCap, 100)}%`;
    }

    const level = sinDatosCumpl
      ? "none"
      : cumplimiento <= 85 ? "low" : cumplimiento <= 95 ? "medium" : "high";
    const colorMap = {
      low: "#FF3B30",
      medium: "#FF9F0A",
      high: "#00FF66"
    };
    const cumplimientoColor = colorMap[level] || "#D9B300";

    if (cumplimientoBar) {
      cumplimientoBar.style.background = cumplimientoColor;
    }

    const velActualEl = document.getElementById("velActualDisplay");
    if (velActualEl) {
      const velMaq = m.velocidadMaquina || 0;
      const velNec = m.velNecesaria || 0;
      velActualEl.className = "vel-actual-value";
      if (velMaq > 0) {
        velActualEl.textContent = velMaq.toLocaleString("es-MX") + " Pzas/Hr";
        if (velNec > 0) {
          velActualEl.classList.add(velMaq >= velNec ? "vel-ok" : "vel-low");
        }
      } else {
        velActualEl.textContent = "-- Pzas/Hr";
      }
    }

    // =========================
    // PANEL CORRIDA
    // =========================
    const partActualEl = document.getElementById("partActual");
    if (partActualEl) partActualEl.textContent = m.partActual || "--";

    const cantidadEl = document.getElementById("cantidad");
    if (cantidadEl) {
      const cantidadCorrida = m.cantidad || "0";
      const cantidadPedido = m.cantidadPedido || "0";
      cantidadEl.textContent = `${cantidadCorrida}/${cantidadPedido}`;
    }

    const cantidadTurnoEl = document.getElementById("cantidadTurno");
    if (cantidadTurnoEl) cantidadTurnoEl.textContent = m.cantidadTurno || "0";

    // Velocidad neta (descuenta cambio+ajuste) cuando hay P75; sino vel. promedio
    const velPromCardEl = document.getElementById("velPromCard");
    const velPromLabelEl = document.getElementById("velPromLabel");
    if (velPromCardEl) {
      if (tieneP75) {
        velPromCardEl.textContent = m.velNetaCorridaFmt || "0";
        if (velPromLabelEl) velPromLabelEl.textContent = "Vel. Neta";
      } else {
        velPromCardEl.textContent = m.velocidadPromedioCorrida || "0";
        if (velPromLabelEl) velPromLabelEl.textContent = "Promedio";
      }
    }

    // Objetivo: P75 neto cuando hay datos, sino objetivo histórico
    const velObjetivoCardEl = document.getElementById("velObjetivoCard");
    const velObjetivoLabelEl = document.getElementById("velObjetivoLabel");
    if (velObjetivoCardEl) {
      if (tieneP75) {
        velObjetivoCardEl.textContent = m.velNetaP75Fmt || "0";
        if (velObjetivoLabelEl) velObjetivoLabelEl.textContent = `P75 neta (${muestrasP75}crridas)`;
      } else {
        velObjetivoCardEl.textContent = m.velocidadObjetivo || "0";
        if (velObjetivoLabelEl) velObjetivoLabelEl.textContent = "Objetivo";
      }
    }

    // Fila cambio+ajuste: solo visible cuando hay P75
    const cambioAjusteRow = document.getElementById("cambioAjusteRow");
    const cambioAjusteActualEl = document.getElementById("cambioAjusteActual");
    const cambioAjusteP75El    = document.getElementById("cambioAjusteP75");
    if (cambioAjusteRow) {
      if (tieneP75 && m.cambioAjusteP75Seg > 0) {
        cambioAjusteRow.style.display = "flex";
        if (cambioAjusteActualEl) cambioAjusteActualEl.textContent = m.cambioAjusteCorrida || "--";
        if (cambioAjusteP75El)    cambioAjusteP75El.textContent    = m.cambioAjusteP75 || "--";
        // Color: verde si actual < meta (cambioP75 + ajusteP75), rojo si mayor
        const metaSumSeg = (m.cambioP75Seg || 0) + (m.ajusteP75Seg || 0);
        const actSumSeg  = m.cambioAjusteCorridaSeg || 0;
        if (cambioAjusteActualEl && metaSumSeg > 0) {
          cambioAjusteActualEl.className = "ca-actual";
          cambioAjusteActualEl.classList.add(actSumSeg <= metaSumSeg ? "ca-ok" : "ca-mal");
        }
      } else {
        cambioAjusteRow.style.display = "none";
      }
    }

    const levelClasses = ["low", "medium", "high"];
    if (cumplimientoValue) {
      levelClasses.forEach((c) => cumplimientoValue.classList.remove(c));
      cumplimientoValue.classList.add(level);
    }
    if (velPromCardEl) {
      levelClasses.forEach((c) => velPromCardEl.classList.remove(c));
      velPromCardEl.classList.add(level);
    }
    if (velObjetivoCardEl) {
      levelClasses.forEach((c) => velObjetivoCardEl.classList.remove(c));
    }

    // ── Panel border + title color: Cumplimiento Velocidad ──
    const panelCumpl = document.getElementById("panelCumplimiento");
    if (panelCumpl) {
      const borderColors = {
        low:    "rgba(255,59,48,0.85)",
        medium: "rgba(255,159,10,0.85)",
        high:   "rgba(0,255,0,0.85)"
      };
      const glowColors = {
        low:    "rgba(255,59,48,0.18)",
        medium: "rgba(255,159,10,0.18)",
        high:   "rgba(0,255,0,0.18)"
      };
      const titleGradients = {
        low:    "linear-gradient(90deg,#c62828 0%,#ff3b30 100%)",
        medium: "linear-gradient(90deg,#c07000 0%,#ffb830 100%)",
        high:   "linear-gradient(90deg,#00b800 0%,#00FF00 100%)"
      };
      panelCumpl.style.borderColor = borderColors[level] || "rgba(217,179,0,0.45)";
      panelCumpl.style.boxShadow   = `0 0 18px ${glowColors[level] || "transparent"}`;
      const cumplTitle = panelCumpl.querySelector(".panel-title");
      if (cumplTitle) cumplTitle.style.background = titleGradients[level] || "linear-gradient(90deg,#F5A623 0%,#FFBD4A 100%)";
    }

    // =========================
    // MICROPAROS ACTUAL vs BENCHMARK (P75 cuando disponible)
    // =========================
    const microparosActualEl = document.getElementById("microparosActual");
    const microparosBenchmarkEl = document.getElementById("microparosBenchmark");
    const microparosDeltaEl = document.getElementById("microparosDelta");
    const parosPorHoraActualEl = document.getElementById("parosPorHoraActual");
    const parosPorHoraBenchmarkEl = document.getElementById("parosPorHoraBenchmark");

    const tiempoMicroActualEl = document.getElementById("tiempoMicroparosActual");
    const tiempoMicroBenchmarkEl = document.getElementById("tiempoMicroparosBenchmark");
    const tiempoMicroDeltaEl = document.getElementById("tiempoMicroparosDelta");

    const actualMicro = Number(m.microparosActual ?? 0);

    // Cuando hay P75 usamos microparosP75 como meta; si no, el benchmark clásico
    const benchMicro = tieneP75
      ? Number(m.microparosP75 ?? 0)
      : Number(m.microparosBenchmark ?? 0);

    const benchTiempo = tieneP75
      ? (m.tiempoTmProdP75 || "00:00:00")
      : (m.tiempoMicroparosBenchmark || "00:00:00");

    const parosPorHoraBench = tieneP75
      ? Number(m.parosPorHoraP75 ?? 0)
      : Number(m.parosPorHoraBenchmark ?? 0);

    // Etiquetas de meta
    const microMetaLabelEl = document.getElementById("microMetaLabel");
    const parosMetaLabelEl = document.getElementById("parosMetaLabel");
    if (microMetaLabelEl) microMetaLabelEl.textContent = tieneP75 ? `Meta P75 (${muestrasP75}crridas)` : "Meta";
    if (parosMetaLabelEl) parosMetaLabelEl.textContent = tieneP75 ? `Meta P75` : "Meta";

    const deltaMicro = actualMicro - benchMicro;
    const deltaMicroText = deltaMicro < 0
      ? `${Math.abs(deltaMicro)} menos que meta`
      : deltaMicro > 0
        ? `${deltaMicro} más que meta`
        : "Igual a la meta";

    const actualTiempo = m.tiempoMicroparosActual || "00:00:00";

    // Delta tiempo: actual TM producción vs benchmark
    const actualTmSeg   = Number(m.tiempoMicroparosActualSeg ?? 0);
    const benchTmSeg    = tieneP75
      ? Number(m.segTmProdP75 ?? 0)
      : Number(m.tiempoMicroparosBenchmarkSeg ?? 0);
    const tiempoDeltaSeg = actualTmSeg - benchTmSeg;
    const tiempoDeltaFmt = m.tiempoMicroparosDelta || "00:00:00";
    const tiempoDeltaTexto = tiempoDeltaSeg < 0
      ? `${tiempoDeltaFmt} menos que meta`
      : tiempoDeltaSeg > 0
        ? `${tiempoDeltaFmt} más que meta`
        : "Igual a la meta";

    if (microparosActualEl) microparosActualEl.textContent = actualMicro;
    if (microparosBenchmarkEl) microparosBenchmarkEl.textContent = benchMicro;
    if (parosPorHoraActualEl) parosPorHoraActualEl.textContent = (Number(m.parosPorHoraActual ?? 0)).toFixed(2);
    if (parosPorHoraBenchmarkEl) parosPorHoraBenchmarkEl.textContent = parosPorHoraBench.toFixed(2);

    // Color caja paros/hora: verde si actual < meta, rojo si mayor
    const paroBoxActualEl = document.getElementById("paroBoxActual");
    if (paroBoxActualEl && parosPorHoraBench > 0) {
      const parosActual = Number(m.parosPorHoraActual ?? 0);
      paroBoxActualEl.className = "paro-box";
      paroBoxActualEl.classList.add(parosActual <= parosPorHoraBench ? "paro-ok" : "paro-mal");
      if (parosPorHoraActualEl) {
        parosPorHoraActualEl.className = "paro-big-value";
        parosPorHoraActualEl.classList.add(parosActual <= parosPorHoraBench ? "paro-val-ok" : "paro-val-mal");
      }
    }

    // ── Panel border + title color: Paros/Hora ──
    const panelParos = document.getElementById("panelParos");
    if (panelParos) {
      const parosActual = Number(m.parosPorHoraActual ?? 0);
      let parosLevel;
      if (parosPorHoraBench <= 0) {
        parosLevel = parosActual === 0 ? "none" : "low";
      } else {
        const ratio = parosActual / parosPorHoraBench;
        parosLevel = ratio <= 1 ? "high" : ratio <= 1.2 ? "medium" : "low";
      }
      const parosBorderColors = {
        none:   "rgba(217,179,0,0.45)",
        low:    "rgba(255,59,48,0.85)",
        medium: "rgba(255,159,10,0.85)",
        high:   "rgba(0,255,0,0.85)"
      };
      const parosGlowColors = {
        none:   "transparent",
        low:    "rgba(255,59,48,0.18)",
        medium: "rgba(255,159,10,0.18)",
        high:   "rgba(0,255,0,0.18)"
      };
      const parosTitleGradients = {
        none:   "linear-gradient(90deg,#F5A623 0%,#FFBD4A 100%)",
        low:    "linear-gradient(90deg,#c62828 0%,#ff3b30 100%)",
        medium: "linear-gradient(90deg,#c07000 0%,#ffb830 100%)",
        high:   "linear-gradient(90deg,#00b800 0%,#00FF00 100%)"
      };
      panelParos.style.borderColor = parosBorderColors[parosLevel];
      panelParos.style.boxShadow   = `0 0 18px ${parosGlowColors[parosLevel]}`;
      const parosTitle = panelParos.querySelector(".panel-title");
      if (parosTitle) parosTitle.style.background = parosTitleGradients[parosLevel];
    }
    if (microparosDeltaEl) {
      microparosDeltaEl.textContent = deltaMicroText;
      microparosDeltaEl.className = "delta-status";
      if (deltaMicro > 0) microparosDeltaEl.classList.add("positive");
      else if (deltaMicro < 0) microparosDeltaEl.classList.add("negative");
    }

    if (tiempoMicroActualEl) tiempoMicroActualEl.textContent = actualTiempo;
    if (tiempoMicroBenchmarkEl) tiempoMicroBenchmarkEl.textContent = benchTiempo;
    if (tiempoMicroDeltaEl) {
      tiempoMicroDeltaEl.textContent = tiempoDeltaTexto;
      tiempoMicroDeltaEl.className = "delta-status";
      if (tiempoDeltaSeg > 0) tiempoMicroDeltaEl.classList.add("positive");
      else if (tiempoDeltaSeg < 0) tiempoMicroDeltaEl.classList.add("negative");
    }

    // ── Panel border + title color: Microparos ──
    const panelMicro = document.getElementById("panelMicroparos");
    if (panelMicro) {
      let microLevel;
      if (benchMicro === 0) {
        microLevel = actualMicro === 0 ? "none" : "low";
      } else {
        const ratio = actualMicro / benchMicro;
        microLevel = ratio <= 1 ? "high" : ratio <= 1.2 ? "medium" : "low";
      }
      const microBorderColors = {
        none:   "rgba(217,179,0,0.45)",
        low:    "rgba(255,59,48,0.85)",
        medium: "rgba(255,159,10,0.85)",
        high:   "rgba(0,255,0,0.85)"
      };
      const microGlowColors = {
        none:   "transparent",
        low:    "rgba(255,59,48,0.18)",
        medium: "rgba(255,159,10,0.18)",
        high:   "rgba(0,255,0,0.18)"
      };
      const microTitleGradients = {
        none:   "linear-gradient(90deg,#F5A623 0%,#FFBD4A 100%)",
        low:    "linear-gradient(90deg,#c62828 0%,#ff3b30 100%)",
        medium: "linear-gradient(90deg,#c07000 0%,#ffb830 100%)",
        high:   "linear-gradient(90deg,#00b800 0%,#00FF00 100%)"
      };
      panelMicro.style.borderColor = microBorderColors[microLevel];
      panelMicro.style.boxShadow   = `0 0 18px ${microGlowColors[microLevel]}`;
      const microTitle = panelMicro.querySelector(".panel-title");
      if (microTitle) microTitle.style.background = microTitleGradients[microLevel];
    }

    // =========================
    // PANEL SETUP — Cambio/Ajuste actual vs P75
    // =========================
    const panelSetup = document.getElementById("panelSetup");
    if (panelSetup) {
      const cambioActSeg = Number(m.cambioCorridaSeg ?? 0);
      const ajusteActSeg = Number(m.ajusteCorridaSeg ?? 0);
      const cambioP75Seg = Number(m.cambioP75Seg ?? 0);
      const ajusteP75Seg = Number(m.ajusteP75Seg ?? 0);

      const hasSetupData = tieneP75 && (cambioP75Seg > 0 || ajusteP75Seg > 0);
      panelSetup.style.display = hasSetupData ? "block" : "none";

      // Delta total cambio+ajuste: texto coloreado estilo microparos
      const setupTotalDeltaEl = document.getElementById("setupTotalDelta");
      const sumActSeg = cambioActSeg + ajusteActSeg;
      const sumP75Seg = cambioP75Seg + ajusteP75Seg;
      if (setupTotalDeltaEl && hasSetupData) {
        const diffSeg   = Math.abs(sumActSeg - sumP75Seg);
        const mm = Math.floor(diffSeg / 60);
        const ss = String(Math.floor(diffSeg % 60)).padStart(2, "0");
        const diffFmt = mm > 0 ? `${mm}:${ss} min` : `${Math.floor(diffSeg)} seg`;
        if (sumActSeg <= sumP75Seg) {
          setupTotalDeltaEl.className = "delta-status negative";
          setupTotalDeltaEl.textContent = diffSeg === 0 ? "Igual a la meta" : `${diffFmt} bajo meta P75`;
        } else {
          setupTotalDeltaEl.className = "delta-status positive";
          setupTotalDeltaEl.textContent = `${diffFmt} sobre meta P75`;
        }
      } else if (setupTotalDeltaEl) {
        setupTotalDeltaEl.textContent = "";
      }

      // ── Panel border + title color: Setup ──
      const setupBorderColors = {
        none: "rgba(245,166,35,0.45)",
        ok:   "rgba(0,255,0,0.85)",
        mal:  "rgba(255,59,48,0.85)"
      };
      const setupGlowColors = {
        none: "transparent",
        ok:   "rgba(0,255,0,0.18)",
        mal:  "rgba(255,59,48,0.18)"
      };
      const setupTitleGradients = {
        none: "linear-gradient(90deg,#F5A623 0%,#FFBD4A 100%)",
        ok:   "linear-gradient(90deg,#00b800 0%,#00FF00 100%)",
        mal:  "linear-gradient(90deg,#c62828 0%,#ff3b30 100%)"
      };
      const setupLevel = !hasSetupData ? "none" : sumActSeg <= sumP75Seg ? "ok" : "mal";
      panelSetup.style.borderColor = setupBorderColors[setupLevel];
      panelSetup.style.boxShadow   = `0 0 18px ${setupGlowColors[setupLevel]}`;
      const setupTitle = panelSetup.querySelector(".panel-title");
      if (setupTitle) setupTitle.style.background = setupTitleGradients[setupLevel];

      if (hasSetupData) {
        // Título con conteo de muestras
        const setupMuestrasEl = document.getElementById("setupMuestras");
        if (setupMuestrasEl) setupMuestrasEl.textContent = muestrasP75;

        // Helper: llena barra y tiempo
        function fillSetupBar(fillId, timeId, actualSeg, p75Seg) {
          const maxSeg = Math.max(actualSeg, p75Seg, 1);
          const fillEl = document.getElementById(fillId);
          const timeEl = document.getElementById(timeId);
          if (fillEl) fillEl.style.width = `${Math.min((actualSeg / maxSeg) * 100, 100)}%`;
          if (timeEl) timeEl.textContent = m[timeId.replace("Fill","Time")] ?? "--";
        }

        // Cambio de modelo
        const cambioActualFill = document.getElementById("cambioActualFill");
        const cambioP75Fill    = document.getElementById("cambioP75Fill");
        const cambioActualTime = document.getElementById("cambioActualTime");
        const cambioP75Time    = document.getElementById("cambioP75Time");
        const cambioDeltaEl    = document.getElementById("cambioDelta");
        const maxCambio = Math.max(cambioActSeg, cambioP75Seg, 1);
        if (cambioActualFill) {
          cambioActualFill.style.width = `${Math.min((cambioActSeg / maxCambio) * 100, 100)}%`;
          cambioActualFill.className = "setup-bar-fill setup-actual";
          if (cambioActSeg > cambioP75Seg + 10)      cambioActualFill.classList.add("alto");
          else if (cambioActSeg < cambioP75Seg - 10) cambioActualFill.classList.add("bajo");
        }
        if (cambioP75Fill)    cambioP75Fill.style.width    = `${Math.min((cambioP75Seg / maxCambio) * 100, 100)}%`;
        if (cambioActualTime) cambioActualTime.textContent = m.cambioCorridaFmt || "00:00:00";
        if (cambioP75Time)    cambioP75Time.textContent    = m.cambioP75Fmt    || "00:00:00";
        if (cambioDeltaEl) {
          const diff = cambioActSeg - cambioP75Seg;
          const absFmt = m.cambioDeltaFmt ?? hhmmss(Math.abs(diff));
          cambioDeltaEl.className = "setup-delta";
          if (diff < -10) {
            cambioDeltaEl.textContent = `${hhmmss(Math.abs(diff))} menos que P75`;
            cambioDeltaEl.classList.add("bajo");
          } else if (diff > 10) {
            cambioDeltaEl.textContent = `${hhmmss(Math.abs(diff))} más que P75`;
            cambioDeltaEl.classList.add("alto");
          } else {
            cambioDeltaEl.textContent = "Igual al P75";
            cambioDeltaEl.classList.add("igual");
          }
        }

        // Ajuste
        const ajusteActualFill = document.getElementById("ajusteActualFill");
        const ajusteP75Fill_   = document.getElementById("ajusteP75Fill");
        const ajusteActualTime = document.getElementById("ajusteActualTime");
        const ajusteP75Time_   = document.getElementById("ajusteP75Time");
        const ajusteDeltaEl    = document.getElementById("ajusteDelta");
        const maxAjuste = Math.max(ajusteActSeg, ajusteP75Seg, 1);
        if (ajusteActualFill) {
          ajusteActualFill.style.width = `${Math.min((ajusteActSeg / maxAjuste) * 100, 100)}%`;
          ajusteActualFill.className = "setup-bar-fill setup-actual";
          if (ajusteActSeg > ajusteP75Seg + 10)      ajusteActualFill.classList.add("alto");
          else if (ajusteActSeg < ajusteP75Seg - 10) ajusteActualFill.classList.add("bajo");
        }
        if (ajusteP75Fill_)   ajusteP75Fill_.style.width   = `${Math.min((ajusteP75Seg / maxAjuste) * 100, 100)}%`;
        if (ajusteActualTime) ajusteActualTime.textContent = m.ajusteCorridaFmt || "00:00:00";
        if (ajusteP75Time_)   ajusteP75Time_.textContent   = m.ajusteP75Fmt    || "00:00:00";
        if (ajusteDeltaEl) {
          const diff = ajusteActSeg - ajusteP75Seg;
          ajusteDeltaEl.className = "setup-delta";
          if (diff < -10) {
            ajusteDeltaEl.textContent = `${hhmmss(Math.abs(diff))} menos que P75`;
            ajusteDeltaEl.classList.add("bajo");
          } else if (diff > 10) {
            ajusteDeltaEl.textContent = `${hhmmss(Math.abs(diff))} más que P75`;
            ajusteDeltaEl.classList.add("alto");
          } else {
            ajusteDeltaEl.textContent = "Igual al P75";
            ajusteDeltaEl.classList.add("igual");
          }
        }
      }
    }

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

    // =========================
    // REORDEN DE KPIS POR ESTADO (rojo → naranja → verde) — tiempo real
    // =========================
    const kpiCards = [
      { id: "kpiOEE",     value: m.oee },
      { id: "kpiDisp",    value: m.disponibilidad },
      { id: "kpiEfic",    value: m.rendimiento },
      { id: "kpiCalidad", value: m.calidad },
    ];
    const kpiRank = { red: 0, orange: 1, green: 2 };
    kpiCards.forEach((k, idx) => {
      const card = document.getElementById(k.id);
      if (!card) return;
      const n = Number(k.value);
      const v = Number.isFinite(n) ? n : 0;
      const lvl = v < 70 ? "red" : v < 90 ? "orange" : "green";
      card.classList.remove("kpi-red", "kpi-orange", "kpi-green");
      card.classList.add("kpi-" + lvl);
      card.style.order = String(kpiRank[lvl] * 10 + idx);
    });

    // =========================
    // TREND ARROWS — 30-min comparison
    // =========================
    const snapNow = Date.now();
    const safeNum = (v) => { const n = Number(v ?? 0); return isNaN(n) ? 0 : n; };
    const _velTrendValue = tieneP75
      ? safeNum(m.velNetaCorrida)
      : safeNum(m.velocidadPromedioCorridaRaw ?? m.velocidadPromedioCorrida);
    _trendHistory.push({
      ts:             snapNow,
      oee:            safeNum(m.oee),
      disponibilidad: safeNum(m.disponibilidad),
      eficiencia:     safeNum(m.rendimiento),
      calidad:        safeNum(m.calidad),
      velProm:        _velTrendValue,
      microActual:    safeNum(m.microparosActual),
      parosHora:      safeNum(m.parosPorHoraActual)
    });

    // Keep up to 40 minutes of history (trim oldest)
    while (_trendHistory.length > 1 && snapNow - _trendHistory[0].ts > 40 * 60 * 1000) {
      _trendHistory.shift();
    }

    // Find reference snapshot closest to 30 min ago (or oldest available)
    const TREND_MS = 30 * 60 * 1000;
    let refSnap = null;
    for (let i = _trendHistory.length - 2; i >= 0; i--) {
      if (snapNow - _trendHistory[i].ts >= TREND_MS) { refSnap = _trendHistory[i]; break; }
    }
    if (!refSnap && _trendHistory.length >= 2) refSnap = _trendHistory[0];

    const r = refSnap;
    setTrendArrow("trendOEE",       safeNum(m.oee),                    r?.oee,            false);
    setTrendArrow("trendDisp",      safeNum(m.disponibilidad),          r?.disponibilidad, false);
    setTrendArrow("trendEfic",      safeNum(m.rendimiento),             r?.eficiencia,     false);
    setTrendArrow("trendCalidad",   safeNum(m.calidad),                 r?.calidad,        false);
    setTrendArrow("trendVelProm",   _velTrendValue, r?.velProm, false);
    setTrendArrow("trendMicro",     safeNum(m.microparosActual),        r?.microActual,    true);
    setTrendArrow("trendParosHora", safeNum(m.parosPorHoraActual),      r?.parosHora,      true);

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

    wrap.style.display = "block";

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
      const viewport = wrap;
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

function updateClock() {
  const el = document.getElementById("sysTime");
  if (!el) return;
  const now = new Date();
  const hh = String(now.getHours()).padStart(2, "0");
  const mm = String(now.getMinutes()).padStart(2, "0");
  el.textContent = `${hh}:${mm}`;
}

// Cargas iniciales
loadMachineData();
loadStatus();
loadAiTicker();
updateClock();

// Intervalos
setInterval(loadMachineData, 3000);
setInterval(loadStatus, 2000);
setInterval(loadAiTicker, 10000);
setInterval(updateClock, 10000);

// ── Slideshow (auto-rotate between machines) ──────────
(function () {
  const SS_KEY   = "ss_active";
  const INT_KEY  = "ss_interval";
  const MACH_KEY = "ss_machines";
  const IDX_KEY  = "ss_index";

  if (sessionStorage.getItem(SS_KEY) !== "1") return;

  const machines   = JSON.parse(sessionStorage.getItem(MACH_KEY) || "[]");
  const intervalSec = Math.max(3, parseInt(sessionStorage.getItem(INT_KEY) || "15", 10));
  if (machines.length === 0) return;

  // Find this machine's index in the rotation list
  const curIdx  = machines.findIndex(m => String(m.id) === String(machineId));
  const nextIdx = curIdx === -1 ? 0 : (curIdx + 1) % machines.length;
  const nextMach = machines[nextIdx];

  // Show overlay
  const overlay  = document.getElementById("ssOverlay");
  const nextEl   = document.getElementById("ssOvNext");
  const fillEl   = document.getElementById("ssOvFill");
  const countEl  = document.getElementById("ssOvCount");
  const stopBtn  = document.getElementById("ssOvStop");

  if (!overlay) return;

  overlay.style.display = "flex";
  nextEl.textContent    = nextMach.nombre;

  let remaining = intervalSec;
  countEl.textContent = `${remaining}s`;

  // Animate fill
  requestAnimationFrame(() => {
    requestAnimationFrame(() => {
      fillEl.style.transition = `width ${intervalSec - 1}s linear`;
      fillEl.style.width = "100%";
    });
  });

  const timer = setInterval(() => {
    remaining--;
    countEl.textContent = `${remaining}s`;
    if (remaining <= 0) {
      clearInterval(timer);
      sessionStorage.setItem(IDX_KEY, String(nextIdx));
      window.location.href = `/mach${nextMach.id}`;
    }
  }, 1000);

  stopBtn.addEventListener("click", () => {
    clearInterval(timer);
    sessionStorage.setItem(SS_KEY, "0");
    overlay.style.display = "none";
  });
})();
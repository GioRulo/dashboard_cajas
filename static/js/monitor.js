(function () {
  const MACHINES = window.MACHINES || [];
  const SUB_LABELS = { 5: "TRANSFORMADORA", 3: "IMPRESORA" };

  function isValidMid(id) {
    return MACHINES.some((mq) => mq.id === id);
  }
  function machineIdFromUrl() {
    const p = new URLSearchParams(window.location.search).get("maquina");
    const n = parseInt(p, 10);
    return Number.isFinite(n) ? n : null;
  }
  const DEFAULT_MID = window.SELECTED_ID || (MACHINES[0] && MACHINES[0].id) || 5;
  const _urlMid = machineIdFromUrl();
  let MID = _urlMid && isValidMid(_urlMid) ? _urlMid : DEFAULT_MID;
  const POLL_MS = 4000;

  const $ = (id) => document.getElementById(id);

  function safeNum(v) {
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  }
  function parseIntComma(v) {
    if (v == null) return null;
    const n = parseInt(String(v).replace(/,/g, ""), 10);
    return Number.isFinite(n) ? n : null;
  }
  function fmtInt(n) {
    return n == null ? "—" : n.toLocaleString("en-US");
  }
  function fmtPct(n) {
    return n == null ? "—" : n.toFixed(1) + "%";
  }
  function secToMMSS(s) {
    if (s == null || s < 0) s = 0;
    const m = Math.floor(s / 60);
    const ss = Math.floor(s % 60);
    return String(m).padStart(2, "0") + ":" + String(ss).padStart(2, "0");
  }
  function secToMin(s) {
    return Math.round((s || 0) / 60);
  }
  function secToHHMMSS(s) {
    if (s == null || s < 0) s = 0;
    s = Math.floor(s);
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const ss = s % 60;
    return String(h).padStart(2, "0") + ":" + String(m).padStart(2, "0") + ":" + String(ss).padStart(2, "0");
  }
  function kpiClass(v, goodAt, warnAt) {
    if (v == null) return "";
    if (v >= goodAt) return "good";
    if (v >= warnAt) return "warn";
    return "bad";
  }

  /* ---------- reloj ---------- */
  function tickClock() {
    const now = new Date();
    $("hdrHora").textContent = now.toLocaleTimeString("es-MX", { hour: "2-digit", minute: "2-digit" });
    $("hdrFecha").textContent = now.toLocaleDateString("es-MX", { day: "2-digit", month: "2-digit", year: "numeric" });
  }
  setInterval(tickClock, 1000);
  tickClock();

  /* ---------- historial cliente para gráficas ---------- */
  const velHistory = [];   // muestras de velocidad
  const planHistory = [];  // { actual, meta } acumulado
  const MAX_SAMPLES = 40;
  let planCeiling = 0;     // techo pegajoso para la gráfica del plan (crece, no encoge)

  function renderVelChart(meta) {
    const wrap = $("velChart");
    if (!wrap) return;
    wrap.innerHTML = "";
    const samples = velHistory.slice(-14);
    // Escala FIJA basada en la meta para que las barras no se reescalen en cada refresco.
    const max = (meta && meta > 0) ? meta * 1.15 : Math.max(...samples, 1);
    samples.forEach((v) => {
      const bar = document.createElement("div");
      bar.className = "vel-bar";
      const pct = Math.max(4, (v / max) * 100);
      bar.style.height = pct + "%";
      if (meta > 0) {
        const r = v / meta;
        if (r < 0.7) bar.classList.add("low");
        else if (r < 0.95) bar.classList.add("mid");
      }
      wrap.appendChild(bar);
    });
  }

  function renderPlanChart(ceiling) {
    const svg = $("planChart");
    if (!svg || planHistory.length < 2) return;
    const W = 400, H = 90, PAD = 4;
    const pts = planHistory.slice(-MAX_SAMPLES);
    // Escala FIJA (el pedido total) para que la línea crezca suave y no salte verticalmente.
    const maxY = (ceiling && ceiling > 0)
      ? ceiling
      : Math.max(...pts.map((p) => Math.max(p.actual, p.meta)), 1);
    const x = (i) => PAD + (i / (pts.length - 1)) * (W - 2 * PAD);
    const y = (v) => {
      const yy = H - PAD - (Math.max(0, v) / maxY) * (H - 2 * PAD);
      return Math.min(H - PAD, Math.max(PAD, yy));
    };
    const line = (key) => pts.map((p, i) => `${x(i).toFixed(1)},${y(p[key]).toFixed(1)}`).join(" ");
    svg.innerHTML =
      `<polyline points="${line("meta")}" fill="none" stroke="#8b95a5" stroke-width="1.5" stroke-dasharray="4 3"/>` +
      `<polyline points="${line("actual")}" fill="none" stroke="#2ee56b" stroke-width="2"/>`;
  }

  /* ---------- alertas derivadas ---------- */
  function buildAlertas(m) {
    const alertas = [];
    const hora = new Date().toLocaleTimeString("es-MX", { hour: "2-digit", minute: "2-digit" });

    const cumpl = safeNum(m.cumplimientoVelocidad);
    if (m.estado === "Corriendo" && cumpl != null && cumpl < 95) {
      alertas.push({
        nivel: cumpl < 70 ? "rojo" : "amarillo",
        titulo: `Velocidad ${cumpl.toFixed(0)}% de la meta`,
        sub: hora,
      });
    }
    const mpAct = safeNum(m.microparosActual);
    const mpP75 = safeNum(m.microparosP75);
    if (mpAct != null && mpP75 != null && mpP75 > 0 && mpAct > mpP75) {
      alertas.push({
        nivel: "rojo",
        titulo: `Microparos: ${mpAct} (meta ${mpP75})`,
        sub: hora,
      });
    }
    if (m.estado && m.estado !== "Corriendo") {
      alertas.push({
        nivel: "amarillo",
        titulo: `Máquina en paro: ${m.estado}`,
        sub: hora,
      });
    }
    return alertas.slice(0, 3);
  }

  function renderAlertas(alertas) {
    const list = $("alertasList");
    const count = $("alertasCount");
    count.textContent = alertas.length;
    if (!alertas.length) {
      list.innerHTML = '<div class="alerta-empty">Sin alertas activas</div>';
      return;
    }
    list.innerHTML = alertas
      .map(
        (a) =>
          `<div class="alerta-item">
             <div class="alerta-ico ${a.nivel}">${a.nivel === "rojo" ? "!" : "⚠"}</div>
             <div class="alerta-txt">${a.titulo}<small>${a.sub}</small></div>
           </div>`
      )
      .join("");
  }

  /* ---------- render principal ---------- */
  function render(m) {
    /* branding dinámico */
    if (m.nombre) {
      $("hdrName").textContent = String(m.nombre).toUpperCase();
      $("hdrSub").firstChild.nodeValue = (SUB_LABELS[MID] || "MÁQUINA") + " ";
      $("hdrMachineNum").textContent = MID;
    }

    /* header */
    const corriendo = m.estado === "Corriendo";
    const estadoText = $("estadoText");
    estadoText.textContent = corriendo ? "PRODUCIENDO" : (m.estado || "PARADA").toUpperCase();
    estadoText.classList.toggle("stopped", !corriendo);
    $("estadoIcon").classList.toggle("stopped", !corriendo);
    $("estadoIcon").textContent = corriendo ? "▶" : "⏸";
    $("estadoDesde").textContent = m.horaInicio ? "Turno desde: " + m.horaInicio : "";

    $("hdrParte").textContent = m.partActual || "—";
    $("hdrOrden").textContent = m.idTrabajoActual || "—";

    const fab = parseIntComma(m.cantidadCorrida);
    const pedido = parseIntComma(m.cantidadPedido);
    if (fab != null && pedido != null && pedido > 0) {
      $("hdrProgreso").textContent = `${fmtInt(fab)} / ${fmtInt(pedido)}`;
      const pct = Math.min(100, (fab / pedido) * 100);
      $("progresoFill").style.width = pct + "%";
      $("progresoPct").textContent = pct.toFixed(0) + "%";
    } else {
      $("hdrProgreso").textContent = "—";
      $("progresoFill").style.width = "0%";
      $("progresoPct").textContent = "";
    }

    /* tiempo restante: piezas faltantes / velocidad promedio de la corrida (estable) */
    const velEta = safeNum(m.velocidadPromedioCorridaRaw) || safeNum(m.velocidadRolling) || safeNum(m.velocidadActualRaw);
    if (fab != null && pedido != null && velEta && velEta > 0) {
      const faltan = Math.max(0, pedido - fab);
      const horas = faltan / velEta;
      const totMin = Math.round(horas * 60);
      const hh = Math.floor(totMin / 60);
      const mm = totMin % 60;
      $("hdrRestante").textContent = String(hh).padStart(2, "0") + ":" + String(mm).padStart(2, "0");
    } else {
      $("hdrRestante").textContent = "--:--";
    }

    /* KPIs */
    const oee = safeNum(m.oee), disp = safeNum(m.disponibilidad),
          rend = safeNum(m.rendimiento), cal = safeNum(m.calidad);
    $("oeeVal").textContent = fmtPct(oee);
    $("oeeVal").className = "kpi-val " + kpiClass(oee, 75, 55);
    $("dispVal").textContent = fmtPct(disp);
    $("dispVal").className = "kpi-val " + kpiClass(disp, 85, 65);
    $("rendVal").textContent = fmtPct(rend);
    $("rendVal").className = "kpi-val " + kpiClass(rend, 85, 65);
    $("calVal").textContent = fmtPct(cal);
    $("calVal").className = "kpi-val " + kpiClass(cal, 98, 90);

    /* Cumplimiento del plan (piezas teóricas del turno vs producción del turno) */
    const metaPzas = safeNum(m.piezasTeoricasAhora);
    const fabTurno = parseIntComma(m.cantidadTurno);
    $("planMeta").textContent = fmtInt(metaPzas);
    $("planActual").textContent = fmtInt(fabTurno);
    const planBadge = $("planBadge");
    if (metaPzas != null && metaPzas > 0 && fabTurno != null) {
      const dif = fabTurno - metaPzas;
      const el = $("planDif");
      el.textContent = (dif > 0 ? "+" : "") + fmtInt(dif);
      el.className = "plan-val " + (dif < 0 ? "neg" : "pos");
      const difPct = Math.abs(dif / metaPzas) * 100;
      planBadge.textContent = (dif < 0 ? "▼ ATRASADO " : "▲ ADELANTADO ") + difPct.toFixed(0) + "%";
      planBadge.className = "plan-badge " + (dif < 0 ? "atrasado" : "adelantado");
      planHistory.push({ actual: fabTurno, meta: metaPzas });
      if (planHistory.length > MAX_SAMPLES) planHistory.shift();
      planCeiling = Math.max(planCeiling, metaPzas, fabTurno);
      renderPlanChart(planCeiling * 1.1);
    } else {
      $("planDif").textContent = "—";
      planBadge.textContent = "";
      planBadge.className = "plan-badge";
    }

    /* Velocidad */
    const velAct = safeNum(m.velocidadPromedioCorridaRaw);
    const velMeta = safeNum(m.velocidadObjetivoRaw);
    const cumplVel = safeNum(m.cumplimientoVelocidad);
    const velPlc = safeNum(m.velocidadMaquina);
    $("hdrVelReal").textContent = velPlc != null ? fmtInt(Math.round(velPlc)) : "—";
    $("velActual").textContent = fmtInt(velAct);
    $("velMeta").textContent = fmtInt(velMeta);
    const cumplEl = $("velCumpl");
    cumplEl.textContent = fmtPct(cumplVel);
    cumplEl.className = "vel-val " + kpiClass(cumplVel, 95, 75);
    const deltaEl = $("velDelta");
    if (velAct != null && velMeta != null) {
      const d = velAct - velMeta;
      deltaEl.textContent = (d >= 0 ? "▲ +" : "▼ ") + fmtInt(d) + " pzas/hr";
      deltaEl.className = "vel-delta " + (d >= 0 ? "pos" : "neg");
    } else {
      deltaEl.textContent = "";
    }
    if (velAct != null && corriendo) {
      velHistory.push(velAct);
      if (velHistory.length > MAX_SAMPLES) velHistory.shift();
    }
    renderVelChart(velMeta || 0);

    /* Frecuencia de paros: 1 paro cada X minutos = 60 / pph */
    const pphAct = safeNum(m.parosPorHoraActual);
    const pphP75 = safeNum(m.parosPorHoraP75);
    $("parosActualMin").textContent = pphAct && pphAct > 0 ? String(Math.round(60 / pphAct)) : "—";
    $("parosMetaMin").textContent = pphP75 && pphP75 > 0 ? String(Math.round(60 / pphP75)) : "—";
    const compEl = $("parosComp");
    const compSub = $("parosCompSub");
    if (pphAct != null && pphP75 != null && pphP75 > 0 && pphAct > 0) {
      const mejora = ((pphP75 - pphAct) / pphP75) * 100;
      compEl.textContent = (mejora >= 0 ? "▲ " : "▼ ") + Math.abs(mejora).toFixed(0) + "%";
      compEl.className = "paros-comp " + (mejora >= 0 ? "pos" : "neg");
      compSub.textContent = mejora >= 0 ? "mejor que P75" : "peor que P75";
    } else {
      compEl.textContent = "—";
      compEl.className = "paros-comp";
      compSub.textContent = "";
    }

    /* Tiempo perdido hoy */
    const microSeg = safeNum(m.tiempoMicroparosActualSeg) || 0;
    const setupSeg = safeNum(m.cambioAjusteCorridaSeg) || 0;
    const muertoParts = String(m.tiempoMuerto || "00:00:00").split(":").map(Number);
    const muertoSeg = (muertoParts[0] || 0) * 3600 + (muertoParts[1] || 0) * 60 + (muertoParts[2] || 0);
    const otrosSeg = Math.max(0, muertoSeg - microSeg - setupSeg);
    const totalSeg = microSeg + setupSeg + otrosSeg;

    $("perdidoTotal").textContent = secToMin(totalSeg);
    $("plMicro").textContent = secToMin(microSeg) + " min";
    $("plSetup").textContent = secToMin(setupSeg) + " min";
    $("plOtros").textContent = secToMin(otrosSeg) + " min";
    const pct = (s) => (totalSeg > 0 ? Math.round((s / totalSeg) * 100) + "%" : "0%");
    $("plMicroPct").textContent = pct(microSeg);
    $("plSetupPct").textContent = pct(setupSeg);
    $("plOtrosPct").textContent = pct(otrosSeg);

    const donut = $("perdidoDonut");
    if (totalSeg > 0) {
      const a1 = (microSeg / totalSeg) * 360;
      const a2 = a1 + (setupSeg / totalSeg) * 360;
      donut.style.background =
        `conic-gradient(#ff4d4d 0deg ${a1}deg, #ffb020 ${a1}deg ${a2}deg, #3ea6ff ${a2}deg 360deg)`;
    } else {
      donut.style.background = "conic-gradient(#333 0deg 360deg)";
    }

    /* Microparos */
    const mpAct = safeNum(m.microparosActual);
    const mpP75 = safeNum(m.microparosP75);
    $("microHoy").textContent = mpAct != null ? mpAct : "—";
    $("microObj").textContent = mpP75 != null ? mpP75 : "—";
    const check = $("microCheck");
    const statusTxt = $("microStatusTxt");
    const statusSub = $("microStatusSub");
    if (mpAct != null && mpP75 != null) {
      const ok = mpAct <= mpP75;
      check.textContent = ok ? "✔" : "✕";
      check.className = "micro-check" + (ok ? "" : " bad");
      statusTxt.textContent = ok ? "EXCELENTE" : "EXCEDIDO";
      statusTxt.className = "micro-status-txt " + (ok ? "good" : "bad");
      const dif = Math.abs(mpP75 - mpAct);
      statusSub.textContent = ok ? `${dif} menos que el P75` : `${dif} más que el P75`;
    } else {
      check.textContent = "—";
      statusTxt.textContent = "—";
      statusSub.textContent = "";
    }
    $("microTiempo").textContent = m.tiempoMicroparosActual || "—";
    $("microProm").textContent = mpAct && mpAct > 0 ? secToHHMMSS(microSeg / mpAct) : "—";

    /* Setup */
    const setActSeg = safeNum(m.cambioAjusteCorridaSeg);
    const setP75Seg = safeNum(m.cambioAjusteP75Seg);
    $("setupActual").textContent = setActSeg != null ? secToMMSS(setActSeg) : "—";
    $("setupMeta").textContent = setP75Seg != null ? secToMMSS(setP75Seg) : "—";
    const sCheck = $("setupCheck");
    const sDelta = $("setupDelta");
    const sSub = $("setupDeltaSub");
    if (setActSeg != null && setP75Seg != null && setP75Seg > 0) {
      const d = setP75Seg - setActSeg; // positivo = mejor
      const ok = d >= 0;
      sCheck.textContent = ok ? "✔" : "✕";
      sCheck.className = "setup-check" + (ok ? "" : " bad");
      sDelta.textContent = secToMMSS(Math.abs(d));
      sDelta.className = "setup-delta " + (ok ? "good" : "bad");
      sSub.textContent = ok ? "mejor" : "más que P75";
    } else {
      sCheck.textContent = "—";
      sDelta.textContent = "—";
      sDelta.className = "setup-delta";
      sSub.textContent = "";
    }
    $("setupAjuste").textContent = m.ajusteCorridaFmt || "—";

    /* Alertas */
    renderAlertas(buildAlertas(m));
  }

  /* ---------- fetch loops ---------- */
  async function poll() {
    const reqMid = MID;
    try {
      const res = await fetch(`/api/machine/${reqMid}`, { cache: "no-store" });
      if (!res.ok || reqMid !== MID) return;
      const m = await res.json();
      if (reqMid === MID && m && !m.error) render(m);
    } catch (e) {
      console.error("Error al cargar datos de la máquina:", e);
    }
  }

  async function pollAI() {
    if (!window.AI_ENABLED) return;
    const reqMid = MID;
    try {
      const res = await fetch(`/api/ai/machine/${reqMid}`, { cache: "no-store" });
      if (!res.ok || reqMid !== MID) return;
      const data = await res.json();
      if (!data.enabled) {
        document.getElementById("iaPanel").style.display = "none";
        return;
      }
      if (reqMid !== MID) return;
      const txt = (data.text || "").trim();
      $("iaText").textContent = txt || "IA: sin mensaje aún...";
    } catch (e) { /* silencioso */ }
  }

  /* ---------- cambio de máquina ---------- */
  function resetForMachine() {
    velHistory.length = 0;
    planHistory.length = 0;
    planCeiling = 0;
    $("hdrVelReal").textContent = "—";
  }

  function switchMachine(newId) {
    if (newId === MID || !isValidMid(newId)) return;
    MID = newId;
    resetForMachine();
    const url = new URL(window.location);
    url.searchParams.set("maquina", MID);
    window.history.replaceState({}, "", url);
    poll();
    pollAI();
  }

  const filterEl = $("machineFilter");
  if (filterEl) {
    filterEl.value = String(MID);
    filterEl.addEventListener("change", (e) => switchMachine(parseInt(e.target.value, 10)));
  }

  poll();
  pollAI();
  setInterval(poll, POLL_MS);
  setInterval(pollAI, 15000);

  /* ======================================================
     COMPARATIVO DE MÁQUINAS — tabla horizontal (6 KPIs)
     ====================================================== */
  const allCache = {};

  function monGrade(v, greenMin, amberMin) {
    if (v == null || isNaN(Number(v))) return "off";
    v = Number(v);
    if (v >= greenMin) return "green";
    if (amberMin != null && v >= amberMin) return "amber";
    return "red";
  }
  function monGradeLower(actual, threshold) {
    if (actual == null || threshold == null || isNaN(actual) || isNaN(threshold) || threshold === 0) return "off";
    const r = actual / threshold;
    if (r <= 1.0)  return "green";
    if (r <= 1.25) return "amber";
    return "red";
  }
  function monPlanColor(d) {
    if (!d || d.apagada || d.estado === "SIN TRABAJO CARGADO") return "off";
    const meta = Number(d.piezasTeoricasAhora);
    const real = Number(String(d.cantidadTurno || "").replace(/,/g, ""));
    if (!meta || isNaN(real)) return "off";
    const pct = (real - meta) / meta * 100;
    if (pct >= -3)  return "green";
    if (pct >= -10) return "amber";
    return "red";
  }
  function monPlanVal(d) {
    if (!d) return "—";
    const meta = Number(d.piezasTeoricasAhora);
    const real = Number(String(d.cantidadTurno || "").replace(/,/g, ""));
    if (!meta || isNaN(real)) return "—";
    const pct = (real - meta) / meta * 100;
    return (pct >= 0 ? "+" : "") + pct.toFixed(1) + "%";
  }
  function monEstadoCls(d) {
    if (!d) return "";
    if (d.apagada) return "apagada";
    if (d.estado === "SIN TRABAJO CARGADO") return "sintrabajo";
    if ((d.estado || "").toLowerCase() === "corriendo") return "corriendo";
    return "parada";
  }
  function monEstadoLbl(d) {
    if (!d) return "—";
    if (d.apagada) return "APAGADA";
    if (d.estado === "SIN TRABAJO CARGADO") return "SIN TRABAJO";
    return (d.estado || "—").toUpperCase();
  }

  const MON_ROWS = [
    {
      type: "ind", label: "OEE",
      cls: d => d.apagada ? "off" : monGrade(d.oee, 65, 50),
      val: d => d.oee != null ? Number(d.oee).toFixed(1) + "%" : "—",
    },
    {
      type: "ind", label: "Cumplimiento Plan",
      cls: d => monPlanColor(d),
      val: d => monPlanVal(d),
    },
    {
      type: "ind", label: "Velocidad (pzas/hr)",
      cls: d => d.apagada ? "off" : monGrade(d.cumplimientoVelocidad, 90, 75),
      val: d => {
        const v = safeNum(d.velocidadPromedioCorridaRaw);
        return v != null ? Math.round(v).toLocaleString("en-US") : "—";
      },
    },
    {
      type: "ind", label: "Microparos",
      cls: d => d.apagada ? "off" : monGradeLower(d.microparosActual, d.microparosP75),
      val: d => d.microparosActual != null ? String(d.microparosActual) : "—",
    },
    {
      type: "ind", label: "Frecuencia Paros",
      cls: d => d.apagada ? "off" : monGradeLower(d.parosPorHoraActual, d.parosPorHoraP75),
      val: d => {
        const v = safeNum(d.parosPorHoraActual);
        return v != null ? v.toFixed(1) + "/hr" : "—";
      },
    },
    {
      type: "ind", label: "Setup",
      cls: d => d.apagada ? "off" : monGradeLower(d.cambioAjusteCorridaSeg, d.cambioAjusteP75Seg),
      val: d => d.cambioCorridaFmt || "—",
    },
  ];

  function renderMonCmp() {
    const wrap = document.getElementById("monCmpWrap");
    if (!wrap) return;

    const thMachines = MACHINES.map(m => {
      const d = allCache[m.id];
      const eCls = d ? monEstadoCls(d) : "";
      const eLbl = d ? monEstadoLbl(d) : "—";
      return `<th class="mcol-maq">
        <div class="mon-maq-name">${m.nombre}</div>
        <div class="mon-maq-estado ${eCls}">${eLbl}</div>
      </th>`;
    }).join("");

    const bodyRows = MON_ROWS.map(row => {
      const cells = MACHINES.map(m => {
        const d = allCache[m.id];
        if (!d) return `<td><div class="mon-ind-wrap"><div class="mon-ind-rect off">—</div></div></td>`;
        const c = row.cls(d);
        const v = row.val(d);
        return `<td><div class="mon-ind-wrap"><div class="mon-ind-rect ${c}">${v}</div></div></td>`;
      }).join("");
      return `<tr class="mrow-ind"><td class="mcol-label">${row.label}</td>${cells}</tr>`;
    }).join("");

    wrap.innerHTML = `
      <table class="mon-cmp-table">
        <colgroup>
          <col class="mcol-label">
          ${MACHINES.map(() => '<col class="mcol-maq">').join("")}
        </colgroup>
        <thead>
          <tr class="mrow-maq-header">
            <th class="mcol-label"></th>
            ${thMachines}
          </tr>
        </thead>
        <tbody>${bodyRows}</tbody>
      </table>`;
  }

  async function pollAllMachines() {
    await Promise.allSettled(MACHINES.map(async m => {
      try {
        const r = await fetch(`/api/machine/${m.id}`, { cache: "no-store" });
        if (r.ok) allCache[m.id] = await r.json();
      } catch (_) {}
    }));
    renderMonCmp();
  }

  pollAllMachines();
  setInterval(pollAllMachines, POLL_MS);
})();

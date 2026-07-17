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

  /* ---------- recarga forzada desde admin ---------- */
  let _reloadToken = null;
  async function checkReloadToken() {
    try {
      const res = await fetch("/api/reload-token", { cache: "no-store" });
      if (!res.ok) return;
      const { token } = await res.json();
      if (_reloadToken === null) { _reloadToken = token; return; }
      if (token !== _reloadToken) window.location.reload();
    } catch (_) { /* silencioso */ }
  }
  setInterval(checkReloadToken, 5000);
  checkReloadToken();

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

  let _bannerIa = "IA: sin mensaje aún...";
  let _bannerAlertas = [];
  let _bannerLastText = "";

  function updateBanner(ia, alertas) {
    if (ia !== null) _bannerIa = ia;
    if (alertas !== null) _bannerAlertas = alertas;
    const parts = [_bannerIa];
    _bannerAlertas.forEach(a => {
      const ico = a.nivel === "rojo" ? "🔴" : "⚠️";
      parts.push(`${ico} ${a.titulo}`);
    });
    const text = parts.join("   ·   ");
    const track = $("bannerTrack");
    if (!track) return;
    if (text === _bannerLastText) return;
    _bannerLastText = text;
    track.textContent = text;
    track.style.animation = "none";
    void track.offsetWidth;
    const dur = Math.max(25, text.length * 0.22) + "s";
    track.style.setProperty("--marquee-dur", dur);
    track.style.animation = `banner-marquee ${dur} linear infinite`;
  }

  function renderAlertas(alertas) {
    updateBanner(null, alertas);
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

    /* Tiempo perdido hoy — barras por concepto */
    const BAR_COLORS = [
      "#ff4d4d","#ffb020","#3ea6ff","#a78bfa","#34d399",
      "#f472b6","#fb923c","#60a5fa","#facc15","#94a3b8"
    ];
    const wrap = $("perdidoBarsWrap");
    const desgloseRaw = Array.isArray(m.parosDesglose) ? m.parosDesglose : [];
    const grupos = { "Producción": 0, "Cambios": 0, "Tintas": 0, "Otros": 0 };
    desgloseRaw.forEach(p => {
      const n = String(p.nombre || "").toLowerCase();
      const seg = Number(p.seg) || 0;
      if (n.includes("cambio de modelo") || n.includes("ajuste")) grupos["Cambios"] += seg;
      else if (n.includes("tinta")) grupos["Tintas"] += seg;
      else if (n.includes("producci")) grupos["Producción"] += seg;
      else grupos["Otros"] += seg;
    });
    const desglose = Object.entries(grupos)
      .filter(([, seg]) => seg > 0)
      .map(([nombre, seg]) => ({ nombre, seg }))
      .sort((a, b) => b.seg - a.seg);
    if (desglose.length === 0) {
      wrap.innerHTML = '<div class="perdido-empty">Sin paros registrados</div>';
    } else {
      const maxSeg = desglose[0].seg;
      wrap.innerHTML = desglose.map((p, i) => {
        const pct = maxSeg > 0 ? Math.round((p.seg / maxSeg) * 100) : 0;
        const min = Math.round(p.seg / 60);
        const color = BAR_COLORS[i % BAR_COLORS.length];
        return `<div class="pb-row">
          <div class="pb-name" title="${p.nombre}">${p.nombre}</div>
          <div class="pb-bar-wrap"><div class="pb-bar" style="width:${pct}%;background:${color}"></div></div>
          <div class="pb-min">${min} min</div>
        </div>`;
      }).join("");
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


    /* Estabilidad Máquina */
    renderEstabilidad(m);

    /* Alertas */
    renderAlertas(buildAlertas(m));
  }

  function renderEstabilidad(m) {
    const score = safeNum(m.estabilidadScore);
    const color = m.estabilidadColor || "rojo";
    const trend = m.estabilidadTrend || "estable";

    const scoreEl = $("stabScore");
    if (scoreEl) {
      scoreEl.textContent = score != null ? score.toFixed(1) : "—";
      scoreEl.className = "stab-score stab-" + color;
    }
    const trendEl = $("stabTrend");
    if (trendEl) {
      if (trend === "mejora")   { trendEl.textContent = "▲"; trendEl.className = "stab-trend trend-up"; }
      else if (trend === "empeora") { trendEl.textContent = "▼"; trendEl.className = "stab-trend trend-down"; }
      else                          { trendEl.textContent = "→"; trendEl.className = "stab-trend trend-flat"; }
    }

    function setBar(barId, pctId, val) {
      const bar = $(barId), pct = $(pctId);
      if (!bar || !pct) return;
      const v = safeNum(val) ?? 0;
      bar.style.width = v.toFixed(0) + "%";
      bar.className = "stab-bar " + (v >= 80 ? "bar-green" : v >= 60 ? "bar-amber" : "bar-red");
      pct.textContent = v.toFixed(0);
    }
    setBar("stabBarA", "stabPctA", m.estabScoreA);
    setBar("stabBarB", "stabPctB", m.estabScoreB);
    setBar("stabBarC", "stabPctC", m.estabScoreC);
    setBar("stabBarD", "stabPctD", m.estabScoreD);
    setBar("stabBarE", "stabPctE", m.estabScoreE);

    const np = $("stabNParos"), mp = $("stabMinPerd"), mc = $("stabMicro10");
    if (np) np.textContent = m.estabNParos10m != null ? m.estabNParos10m : "—";
    if (mp) mp.textContent = m.estabSegPerdidos10m != null ? Math.round(m.estabSegPerdidos10m / 60) + " min" : "—";
    if (mc) mc.textContent = m.estabMicroparos10m != null ? m.estabMicroparos10m : "—";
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
        /* IA deshabilitada — banner oculto */
        const bs = document.getElementById("bannerStrip");
        if (bs) bs.style.display = "none";
        return;
      }
      if (reqMid !== MID) return;
      const txt = (data.text || "").trim();
      updateBanner(txt || "IA: sin mensaje aún...", null);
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
})();

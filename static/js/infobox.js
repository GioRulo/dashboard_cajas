const cfg = window.INFOBOX_CONFIG;

let machines = [];
let machineIndex = 0;

let mediaFiles = [];
let mediaIndex = 0;

let machineTimer = null; // AHORA setTimeout dinámico
let mediaTimer = null;

let tickerItems = [];
let tickerIndex = 0;
let tickerTimer = null;

async function fetchJSON(url){
  const r = await fetch(url, { cache: "no-store" });
  if(!r.ok) throw new Error(`HTTP ${r.status} ${url}`);
  return r.json();
}

function clampPct(v){
  let n = Number(v);
  if(!Number.isFinite(n)) n = 0;
  n = Math.max(0, Math.min(100, n));
  return n;
}

/* ---------- DONUT ---------- */
function renderDonut(containerId, label, value){
  const v = clampPct(value);

  // Ajustes "a prueba de recorte"
  const vb = 140;
  const center = vb / 2;
  const r = 56;
  const c = 2 * Math.PI * r;
  const dash = (v/100) * c;

  document.getElementById(containerId).innerHTML = `
    <div class="donut-wrap">
      <svg viewBox="0 0 ${vb} ${vb}" class="donut-svg" aria-label="${label}">
        <circle cx="${center}" cy="${center}" r="${r}" class="donut-bg"></circle>
        <circle cx="${center}" cy="${center}" r="${r}" class="donut-fg"
          stroke-dasharray="${dash} ${c}">
        </circle>
      </svg>

      <div class="donut-center">
        <div class="donut-val">${Math.round(v)}%</div>
        <div class="donut-lbl">${label}</div>
      </div>
    </div>
  `;
}

/* ---------- MEDIA ---------- */
function showMedia(){
  const box = document.getElementById("media");
  const hint = document.getElementById("mediaHint");
  box.innerHTML = "";

  if(!mediaFiles.length){
    hint.textContent = `Sin media en uploads/machines/${machines[machineIndex]?.id}/`;
    box.innerHTML = `
      <div style="color:rgba(255,255,255,0.65);font-size:clamp(18px,1.8vw,34px);padding:24px;text-align:center;">
        Agrega imágenes/videos en <b style="color:#D9B300">uploads/machines/${machines[machineIndex]?.id}/</b>
      </div>`;
    return;
  }

  const item = mediaFiles[mediaIndex];
  hint.textContent = item.name;

  if(item.type === "video"){
    const v = document.createElement("video");
    v.src = item.url;
    v.autoplay = true;
    v.muted = true;
    v.loop = true;
    v.playsInline = true;
    box.appendChild(v);
  }else{
    const img = document.createElement("img");
    img.src = item.url;
    img.alt = item.name;
    box.appendChild(img);
  }
}

function restartMediaRotation(){
  if(mediaTimer) clearInterval(mediaTimer);
  mediaTimer = setInterval(() => {
    if(!mediaFiles.length) return;
    mediaIndex = (mediaIndex + 1) % mediaFiles.length;
    showMedia();
  }, (cfg.mediaRotateSeconds || 10) * 1000);
}

/* ---------- MACHINE ---------- */
async function refreshMachines(){
  const data = await fetchJSON("/api/machines");
  machines = data.machines || [];
  if(machineIndex >= machines.length) machineIndex = 0;
}

/**
 * Carga máquina y retorna los segundos que debe permanecer visible.
 * Regla: mínimo cfg.machineRotateSeconds, pero si hay N medias -> N * cfg.mediaRotateSeconds.
 */
async function loadMachine(m) {
  // Título (arriba)
  document.getElementById("machineTitle").textContent =
    m.nombre || `Máquina ${m.id}`;

  // Traer datos desde tu cache
  const d = await fetchJSON(`/api/machine/${m.id}`);

  // ---- Estado: pill a la derecha ----
  const statusEl = document.getElementById("machineStatus");
  const subEl = document.getElementById("machineSub");

  let estadoTxt = "—";
  let estadoClass = "";

  if (d?.apagada) {
    estadoTxt = "APAGADA";
    estadoClass = "apagada";
  } else if ((d?.estado || "") === "SIN TRABAJO CARGADO") {
    estadoTxt = "SIN TRABAJO";
    estadoClass = "sintrabajo";
  } else if ((d?.estado || "").toLowerCase() === "corriendo") {
    estadoTxt = "CORRIENDO";
    estadoClass = "corriendo";
  } else {
    estadoTxt = (d?.estado || "PARADA").toUpperCase();
    estadoClass = "parada";
  }

  statusEl.className = `status-pill ${estadoClass}`;
  statusEl.textContent = estadoTxt;

  // Subtítulo (abajo del título): solo info
  subEl.textContent = `Actualización: ${new Date().toLocaleTimeString()}`;

  // ---- Donuts ----
  renderDonut("d_oee", "OEE", d?.oee);
  renderDonut("d_disp", "Disponibilidad", d?.disponibilidad);
  renderDonut("d_rend", "Eficiencia", d?.rendimiento);
  renderDonut("d_cal", "Calidad", d?.calidad);

  // ---- Media local ----
  const media = await fetchJSON(`/api/infobox/machine/${m.id}/media`);
  mediaFiles = media?.files || [];
  mediaIndex = 0;
  showMedia();
  restartMediaRotation();

  // ---- Duración dinámica por máquina ----
  const baseSec = Number(cfg.machineRotateSeconds || 25);
  const perMediaSec = Number(cfg.mediaRotateSeconds || 10);
  const n = mediaFiles.length || 0;

  // Si hay 3 medias y 10s, hold=30; si n=0, hold=25; si n=2, hold=25 (mínimo)
  const holdSec = Math.max(baseSec, n * perMediaSec);

  return holdSec;
}

/* scheduling dinámico */
function scheduleNextMachine(holdSeconds){
  if(machineTimer) clearTimeout(machineTimer);

  const sec = Math.max(1, Number(holdSeconds || cfg.machineRotateSeconds || 25));

  machineTimer = setTimeout(async () => {
    if(!machines.length) return;
    machineIndex = (machineIndex + 1) % machines.length;
    await rotateMachine(); // rotateMachine vuelve a programar
  }, sec * 1000);
}

async function rotateMachine(){
  if(!machines.length){
    document.getElementById("machineTitle").textContent = "Sin máquinas";
    document.getElementById("machineSub").textContent = "Revisa /api/machines";
    scheduleNextMachine(cfg.machineRotateSeconds || 25);
    return;
  }

  const m = machines[machineIndex];
  try {
    const holdSec = await loadMachine(m);
    scheduleNextMachine(holdSec);
  } catch(err) {
    console.error("[InfoBox] Error cargando máquina", m?.id, err);
    document.getElementById("machineSub").textContent = `Error: ${err.message} — reintentando…`;
    // siempre reprograma para no quedarse pasmado
    scheduleNextMachine(cfg.machineRotateSeconds || 25);
  }
}

/* ---------- TICKER ---------- */
async function refreshTicker(){
  const data = await fetchJSON("/api/infobox/ticker");
  tickerItems = data.items || [];
  tickerIndex = 0;
}

function applyTickerImportance(imp){
  const t = document.getElementById("ticker");
  if(!t) return;

  t.classList.remove("low","med","high");

  const v = String(imp || "baja").toLowerCase();
  if(v === "alta" || v === "high") t.classList.add("high");
  else if(v === "media" || v === "med") t.classList.add("med");
  else t.classList.add("low");
}

/* ticker inteligente: si cabe, normal; si no, marquee */
function setTickerTextSmart(text, durMs){
  const el = document.getElementById("tickerText");
  if(!el) return;

  el.classList.remove("marquee");
  el.style.removeProperty("--marquee-duration");
  el.innerHTML = "";

  const span = document.createElement("span");
  span.textContent = text || "—";
  el.appendChild(span);

  requestAnimationFrame(() => {
    const needsScroll = span.scrollWidth > el.clientWidth;

    if(needsScroll){
      el.classList.add("marquee");

      // usa la duración del mensaje para el scroll (mínimo 6s)
      const seconds = Math.max(6, Math.round(durMs / 1000));
      el.style.setProperty("--marquee-duration", `${seconds}s`);

      // reinicia animación
      span.style.animation = "none";
      span.offsetHeight; // reflow
      span.style.animation = "";
    }
  });
}

function setTickerTextSmart(text, durMs){
  const el = document.getElementById("tickerText");
  if(!el) return;

  // reset
  el.classList.remove("marquee");
  el.style.removeProperty("--marquee-duration");
  el.innerHTML = "";

  const span = document.createElement("span");
  span.textContent = text || "—";
  el.appendChild(span);

  // Esperar a que el navegador calcule tamaños (y fuentes)
  const doMeasure = () => {
    const needsScroll = (span.scrollWidth - el.clientWidth) > 10;

    if(needsScroll){
      el.classList.add("marquee");

      // EXACTO: duración del mensaje (ej 8s)
      const seconds = Math.max(2, Math.round(durMs / 1000));
      el.style.setProperty("--marquee-duration", `${seconds}s`);

      // Reinicia animación SIEMPRE
      span.style.animation = "none";
      span.offsetHeight; // reflow
      span.style.animation = "";
    }
  };

  // 1) frame
  requestAnimationFrame(() => {
    // 2) micro delay extra para asegurar medición en flex/TV
    setTimeout(doMeasure, 50);
  });
}


function playTicker(){
  if(tickerTimer) clearTimeout(tickerTimer);

  const durMsDefault = (cfg.tickerDefaultSeconds || 6) * 1000;
  const item = tickerItems.length ? tickerItems[tickerIndex] : null;

  const durMs = item ? ((item.duracion || cfg.tickerDefaultSeconds || 6) * 1000) : durMsDefault;

  if(!item){
    setTickerTextSmart("—", durMs);
    applyTickerImportance("baja");
    tickerTimer = setTimeout(playTicker, durMs);
    return;
  }

  applyTickerImportance(item.importancia);
  setTickerTextSmart(item.mensaje, durMs);

  tickerTimer = setTimeout(() => {
    tickerIndex = (tickerIndex + 1) % tickerItems.length;
    playTicker();
  }, durMs);
}


/* ---------- BOOT ---------- */
async function boot(){
  // Cargar temporización guardada en BD (sobreescribe los defaults del HTML)
  try {
    const t = await fetchJSON("/api/infobox/timing");
    if (t.machineRotateSec) cfg.machineRotateSeconds = t.machineRotateSec;
    if (t.mediaRotateSec)   cfg.mediaRotateSeconds   = t.mediaRotateSec;
  } catch(_) {}

  await refreshMachines();
  setInterval(refreshMachines, (cfg.machinesRefreshSeconds || 60) * 1000);

  await refreshTicker();
  setInterval(refreshTicker, (cfg.tickerRefreshSeconds || 5) * 1000);
  playTicker();

  machineIndex = 0;
  await rotateMachine();
}

boot().catch(err => {
  console.error(err);
  document.getElementById("machineTitle").textContent = "Error cargando InfoBox";
  document.getElementById("machineSub").textContent = String(err);
});

// =========================
// BOTÓN SECRETO -> ADMIN
// Mantén presionado "INFO" 2.5s
// =========================
(function secretAdmin(){
  const badge = document.querySelector(".ticker-badge");
  if(!badge) return;

  let timer = null;

  const startHold = (e) => {
    e.preventDefault?.();
    if(timer) return;

    timer = setTimeout(() => {
      timer = null;
      window.location.href = "/infobox/admin";
    }, 2500);
  };

  const cancelHold = () => {
    if(timer){
      clearTimeout(timer);
      timer = null;
    }
  };

  badge.addEventListener("mousedown", startHold);
  badge.addEventListener("mouseup", cancelHold);
  badge.addEventListener("mouseleave", cancelHold);

  badge.addEventListener("touchstart", startHold, { passive:false });
  badge.addEventListener("touchend", cancelHold);
  badge.addEventListener("touchcancel", cancelHold);

  badge.style.cursor = "pointer";
})();

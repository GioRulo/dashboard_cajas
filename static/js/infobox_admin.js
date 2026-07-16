function qs(sel){ return document.querySelector(sel); }
function el(tag, cls){ const e=document.createElement(tag); if(cls) e.className=cls; return e; }

async function fetchJSON(url, opt={}){
  const r = await fetch(url, { cache:"no-store", ...opt });
  const j = await r.json().catch(()=> ({}));
  if(!r.ok) throw new Error(j.error || `HTTP ${r.status}`);
  return j;
}

// ==========================================
//  TABS
// ==========================================
function initTabs(){
  document.querySelectorAll(".tab-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach(p => p.style.display = "none");
      btn.classList.add("active");
      const panel = document.getElementById("panel" + btn.dataset.tab);
      if(panel) panel.style.display = "";
      if(btn.dataset.tab === "Media") loadMedia();
    });
  });
}

// ==========================================
//  ANUNCIOS (TICKER)
// ==========================================
function setStatus(msg, bad=false){
  const s = qs("#status");
  if(!s) return;
  s.textContent = msg;
  s.classList.toggle("bad", !!bad);
}

function rowTemplate(item){
  const tr = el("tr");

  const tdA = el("td");
  const chk = el("input");
  chk.type = "checkbox";
  chk.checked = String(item.activo ?? 1) === "1";
  tdA.appendChild(chk);

  const tdI = el("td");
  const sel = el("select");
  ["baja","media","alta"].forEach(v=>{
    const o = el("option");
    o.value=v; o.textContent=v.toUpperCase();
    if((item.importancia||"baja")===v) o.selected=true;
    sel.appendChild(o);
  });
  tdI.appendChild(sel);

  const tdD = el("td");
  const inpD = el("input");
  inpD.type = "number";
  inpD.min = "2";
  inpD.value = item.duracion ?? 6;
  tdD.appendChild(inpD);

  const tdM = el("td");
  const inpM = el("input");
  inpM.type = "text";
  inpM.value = item.mensaje ?? "";
  inpM.placeholder = "Escribe el mensaje…";
  tdM.appendChild(inpM);

  const tdX = el("td");
  const btnX = el("button");
  btnX.textContent = "🗑";
  btnX.className = "danger";
  btnX.onclick = () => tr.remove();
  tdX.appendChild(btnX);

  tr.append(tdA, tdI, tdD, tdM, tdX);

  tr._get = () => ({
    activo: chk.checked ? 1 : 0,
    importancia: sel.value,
    duracion: Number(inpD.value || 6),
    mensaje: String(inpM.value || "").trim()
  });

  return tr;
}

async function loadTicker(){
  setStatus("Cargando…");
  const data = await fetchJSON(`/api/infobox/admin/ticker`);
  const body = qs("#rows");
  body.innerHTML = "";
  (data.items || []).forEach(it => body.appendChild(rowTemplate(it)));
  setStatus("Listo");
}

async function saveTicker(){
  setStatus("Guardando…");
  const rows = Array.from(qs("#rows").children);
  const items = rows.map(r => r._get()).filter(x => x.mensaje);
  await fetchJSON(`/api/infobox/admin/ticker`, {
    method:"POST",
    headers:{"Content-Type":"application/json"},
    body: JSON.stringify({ items })
  });
  setStatus("Guardado ✅");
}

function addRow(){
  qs("#rows").appendChild(rowTemplate({ activo:1, importancia:"baja", duracion:6, mensaje:"" }));
}

qs("#btnReload").onclick = () => loadTicker().catch(e=>setStatus(e.message,true));
qs("#btnSave").onclick   = () => saveTicker().catch(e=>setStatus(e.message,true));
qs("#btnAdd").onclick    = () => addRow();

// ==========================================
//  MEDIOS POR MÁQUINA
// ==========================================
const MACHINES = [
  { id:1, nombre:"Miniline" },
  { id:2, nombre:"Midline"  },
  { id:3, nombre:"DRO"      },
  { id:5, nombre:"Trasline" }
];

let currentMachineId = MACHINES[0].id;

function setMediaStatus(msg, bad=false){
  const s = qs("#mediaStatus");
  if(!s) return;
  s.textContent = msg;
  s.classList.toggle("bad", !!bad);
}

function buildMachineTabs(){
  const wrap = qs("#machineTabs");
  if(!wrap) return;
  wrap.innerHTML = "";
  MACHINES.forEach(m => {
    const btn = el("button", "machine-tab" + (m.id === currentMachineId ? " active" : ""));
    btn.textContent = m.nombre;
    btn.addEventListener("click", () => {
      currentMachineId = m.id;
      wrap.querySelectorAll(".machine-tab").forEach(b => b.classList.toggle("active", b === btn));
      loadMedia();
    });
    wrap.appendChild(btn);
  });
}

function setStorageBadge(isGcs){
  const hdr = qs(".media-header");
  if(!hdr) return;
  let badge = hdr.querySelector(".storage-badge");
  if(!badge){ badge = el("span","storage-badge"); hdr.appendChild(badge); }
  if(isGcs){
    badge.className = "storage-badge gcs";
    badge.textContent = "☁ Google Cloud Storage";
  } else {
    badge.className = "storage-badge local";
    badge.textContent = "💾 Local";
  }
}

async function loadMedia(){
  setMediaStatus("Cargando…");
  const grid = qs("#mediaGrid");
  grid.innerHTML = "";
  try {
    const data = await fetchJSON(`/api/infobox/admin/machine/${currentMachineId}/media`);
    setStorageBadge(!!data.gcs);
    const files = data.files || [];
    if(files.length === 0){
      const empty = el("div","media-empty");
      empty.textContent = "Sin medios para esta máquina";
      grid.appendChild(empty);
    } else {
      files.forEach(f => grid.appendChild(mediaCard(f)));
    }
    setMediaStatus(`${files.length} archivo(s)`);
  } catch(e){
    setMediaStatus(e.message, true);
  }
}

function mediaCard(file){
  const card = el("div","media-card");

  if(file.type === "video"){
    const thumb = el("div","media-thumb-video");
    thumb.textContent = "▶";
    card.appendChild(thumb);
  } else {
    const img = el("img");
    img.className = "media-thumb";
    img.src = file.url;
    img.alt = file.name;
    img.loading = "lazy";
    card.appendChild(img);
  }

  const info = el("div","media-info");
  const nameSpan = el("span");
  nameSpan.textContent = file.name;
  const delBtn = el("button","media-del");
  delBtn.textContent = "🗑";
  delBtn.title = "Eliminar";
  delBtn.onclick = () => confirmDelete(file.name, card);
  info.appendChild(nameSpan);
  info.appendChild(delBtn);
  card.appendChild(info);

  return card;
}

async function confirmDelete(filename, card){
  if(!confirm(`¿Eliminar "${filename}"?`)) return;
  setMediaStatus("Eliminando…");
  try {
    await fetchJSON(
      `/api/infobox/admin/machine/${currentMachineId}/media/${encodeURIComponent(filename)}`,
      { method:"DELETE" }
    );
    card.remove();
    const grid = qs("#mediaGrid");
    if(grid.children.length === 0){
      const empty = el("div","media-empty");
      empty.textContent = "Sin medios para esta máquina";
      grid.appendChild(empty);
    }
    setMediaStatus("Eliminado ✅");
  } catch(e){
    setMediaStatus(e.message, true);
  }
}

async function uploadFiles(files){
  if(!files || files.length === 0) return;
  const prog = qs("#uploadProgress");
  prog.style.display = "block";
  let ok=0, fail=0;
  for(const f of files){
    prog.textContent = `Subiendo ${f.name}…`;
    try {
      const fd = new FormData();
      fd.append("file", f);
      const r = await fetch(
        `/api/infobox/admin/machine/${currentMachineId}/media/upload`,
        { method:"POST", body:fd }
      );
      const j = await r.json().catch(()=>({}));
      if(!r.ok) throw new Error(j.error || `HTTP ${r.status}`);
      ok++;
    } catch(e){
      fail++;
      prog.textContent = `Error: ${e.message}`;
    }
  }
  prog.textContent = `${ok} subido(s)${fail ? `, ${fail} con error` : ""} ✅`;
  await loadMedia();
  setTimeout(() => { prog.style.display="none"; }, 3500);
}

function initUploadZone(){
  const zone    = qs("#uploadZone");
  const input   = qs("#fileInput");
  const btnPick = qs("#btnPick");
  if(!zone || !input || !btnPick) return;

  btnPick.addEventListener("click", () => input.click());
  input.addEventListener("change", () => uploadFiles(Array.from(input.files)));

  zone.addEventListener("dragover",  e => { e.preventDefault(); zone.classList.add("drag-over"); });
  zone.addEventListener("dragleave", ()=> zone.classList.remove("drag-over"));
  zone.addEventListener("drop", e => {
    e.preventDefault();
    zone.classList.remove("drag-over");
    uploadFiles(Array.from(e.dataTransfer.files));
  });
}

// ==========================================
//  INIT
// ==========================================
// ==========================================
//  MÁQUINAS HABILITADAS
// ==========================================
let _maquinasData = [];

function setMaquinasStatus(msg, bad=false){
  const s = qs("#statusMaquinas");
  if(!s) return;
  s.textContent = msg;
  s.classList.toggle("bad", !!bad);
}

async function loadMaquinas(){
  setMaquinasStatus("Cargando…");
  try {
    const data = await fetchJSON("/api/infobox/admin/machines");
    _maquinasData = data.machines || [];
    renderMaquinas();
    setMaquinasStatus("Listo");
  } catch(e){
    setMaquinasStatus(e.message, true);
  }
}

function renderMaquinas(){
  const list = qs("#maquinasList");
  if(!list) return;
  list.innerHTML = "";
  _maquinasData.forEach((m, i) => {
    const row = el("div", "maq-row");

    const label = el("span", "maq-name");
    label.textContent = m.nombre;

    const togWrap = el("label", "toggle-wrap");
    const inp = el("input");
    inp.type = "checkbox";
    inp.checked = !!m.enabled;
    inp.addEventListener("change", () => { _maquinasData[i].enabled = inp.checked; });
    const slider = el("span", "toggle-slider");
    togWrap.appendChild(inp);
    togWrap.appendChild(slider);

    const hint = el("span", "maq-hint");
    hint.textContent = m.enabled ? "Visible en carrusel" : "Oculta del carrusel";
    inp.addEventListener("change", () => {
      hint.textContent = inp.checked ? "Visible en carrusel" : "Oculta del carrusel";
    });

    row.appendChild(label);
    row.appendChild(togWrap);
    row.appendChild(hint);
    list.appendChild(row);
  });
}

async function saveMaquinas(){
  setMaquinasStatus("Guardando…");
  try {
    await fetchJSON("/api/infobox/admin/machines", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ machines: _maquinasData })
    });
    setMaquinasStatus("Guardado ✅");
  } catch(e){
    setMaquinasStatus(e.message, true);
  }
}

qs("#btnSaveMaquinas").onclick = () => saveMaquinas();

// ==========================================
//  TEMPORIZACIÓN
// ==========================================
function setTimingStatus(msg, bad=false){
  const s = qs("#timingStatus");
  if(!s) return;
  s.textContent = msg;
  s.classList.toggle("bad", !!bad);
}

async function loadTiming(){
  try {
    const t = await fetchJSON("/api/infobox/admin/timing");
    const mEl = qs("#timingMachine");
    const iEl = qs("#timingMedia");
    if(mEl && t.machineRotateSec) mEl.value = t.machineRotateSec;
    if(iEl && t.mediaRotateSec)   iEl.value = t.mediaRotateSec;
  } catch(e){
    setTimingStatus(e.message, true);
  }
}

async function saveTiming(){
  setTimingStatus("Guardando…");
  try {
    const machineRotateSec = parseInt(qs("#timingMachine").value, 10);
    const mediaRotateSec   = parseInt(qs("#timingMedia").value, 10);
    await fetchJSON("/api/infobox/admin/timing", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ machineRotateSec, mediaRotateSec })
    });
    setTimingStatus("Guardado ✅ — aplica al próximo ciclo de la TV");
  } catch(e){
    setTimingStatus(e.message, true);
  }
}

qs("#btnSaveTiming").onclick = () => saveTiming();

// ==========================================
//  FORZAR RECARGA EN TODAS LAS PANTALLAS
// ==========================================
qs("#btnForceReload").onclick = async () => {
  const btn = qs("#btnForceReload");
  const st  = qs("#forceReloadStatus");
  btn.disabled = true;
  st.style.color = "#aaa";
  st.textContent = "Enviando…";
  try {
    const res = await fetch("/api/admin/force-reload", { method: "POST" });
    const data = await res.json();
    if (data.ok) {
      st.style.color = "#2ed3a3";
      st.textContent = "✅ Recarga enviada — las pantallas se actualizarán en ≤5 s";
    } else {
      st.style.color = "#ff4d4d";
      st.textContent = data.error || "Error";
    }
  } catch (e) {
    st.style.color = "#ff4d4d";
    st.textContent = "Error de red";
  }
  setTimeout(() => { btn.disabled = false; st.textContent = ""; }, 6000);
};

// ==========================================
//  INIT
// ==========================================
initTabs();
buildMachineTabs();
initUploadZone();
loadTicker().catch(e => setStatus(e.message, true));

// Hook tab click for Maquinas & Media
document.querySelectorAll(".tab-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    if(btn.dataset.tab === "Maquinas") loadMaquinas();
    if(btn.dataset.tab === "Media")    loadTiming();
  });
});

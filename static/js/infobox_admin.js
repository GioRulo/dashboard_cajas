function qs(sel){ return document.querySelector(sel); }
function el(tag, cls){ const e=document.createElement(tag); if(cls) e.className=cls; return e; }

async function fetchJSON(url, opt={}){
  const r = await fetch(url, { cache:"no-store", ...opt });
  const j = await r.json().catch(()=> ({}));
  if(!r.ok) throw new Error(j.error || `HTTP ${r.status}`);
  return j;
}

function setStatus(msg, bad=false){
  const s = qs("#status");
  s.textContent = msg;
  s.classList.toggle("bad", !!bad);
}

function rowTemplate(item){
  const tr = el("tr");

  // activo
  const tdA = el("td");
  const chk = el("input");
  chk.type = "checkbox";
  chk.checked = String(item.activo ?? 1) === "1";
  tdA.appendChild(chk);

  // importancia
  const tdI = el("td");
  const sel = el("select");
  ["baja","media","alta"].forEach(v=>{
    const o = el("option");
    o.value=v; o.textContent=v.toUpperCase();
    if((item.importancia||"baja")===v) o.selected=true;
    sel.appendChild(o);
  });
  tdI.appendChild(sel);

  // duración
  const tdD = el("td");
  const inpD = el("input");
  inpD.type = "number";
  inpD.min = "2";
  inpD.value = item.duracion ?? 6;
  tdD.appendChild(inpD);

  // mensaje
  const tdM = el("td");
  const inpM = el("input");
  inpM.type = "text";
  inpM.value = item.mensaje ?? "";
  inpM.placeholder = "Escribe el mensaje…";
  tdM.appendChild(inpM);

  // borrar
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

async function load(){
  setStatus("Cargando…");
  const data = await fetchJSON(`/api/infobox/admin/ticker`);
  const body = qs("#rows");
  body.innerHTML = "";
  (data.items || []).forEach(it => body.appendChild(rowTemplate(it)));
  setStatus("Listo");
}

async function save(){
  setStatus("Guardando…");
  const rows = Array.from(qs("#rows").children);
  const items = rows.map(r => r._get()).filter(x => x.mensaje);

  await fetchJSON(`/api/infobox/admin/ticker`, {
    method:"POST",
    headers: { "Content-Type":"application/json" },
    body: JSON.stringify({ items })
  });

  setStatus("Guardado ✅");
}

function addRow(){
  qs("#rows").appendChild(rowTemplate({ activo:1, importancia:"baja", duracion:6, mensaje:"" }));
}

qs("#btnReload").onclick = () => load().catch(e=>setStatus(e.message,true));
qs("#btnSave").onclick = () => save().catch(e=>setStatus(e.message,true));
qs("#btnAdd").onclick = () => addRow();

load().catch(e=>setStatus(e.message,true));

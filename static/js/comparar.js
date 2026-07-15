// =============================================
//  Comparativo de Máquinas
// =============================================

const MACHINES = window.MACHINES || [];
const POLL_MS  = 4000;

// Máquinas activas (Set de ids)
let selected = new Set(MACHINES.map(m => m.id));

// Cache de últimos datos por id
const cache = {};

// ---- Umbrales ----
// grade(value, greenMin, [amberMin]) -> "green" | "amber" | "red"
function grade(v, greenMin, amberMin = null) {
  if (v === null || v === undefined || isNaN(v)) return "off";
  if (v >= greenMin) return "green";
  if (amberMin !== null && v >= amberMin) return "amber";
  return "red";
}

// grade donde MENOR es mejor (paros, setup, microparos)
// Returns green if actual <= threshold
function gradeLower(actual, threshold) {
  if (actual === null || actual === undefined || isNaN(actual) || threshold === null) return "off";
  const ratio = actual / threshold;
  if (ratio <= 1.0)  return "green";
  if (ratio <= 1.25) return "amber";
  return "red";
}

// ---- Formato ----
function fmtPct(v)  { return v === null || isNaN(v) ? "—" : `${Number(v).toFixed(1)}%`; }
function fmtInt(v)  { return v === null || isNaN(v) ? "—" : Number(v).toLocaleString("es-MX"); }
function fmtMin(s)  {
  if (s === null || isNaN(s)) return "—";
  const m = Math.round(s / 60);
  return `${m} min`;
}

// ---- Definición de indicadores ----
// Cada indicador: { section?, label, dotClass(d), valueStr(d), valueClass(d) }
function buildIndicators(d) {
  // Apagada o sin trabajo → mostrar todo gris
  const off = !!d.apagada || d.estado === "SIN TRABAJO CARGADO";

  function dot(cls)   { return off ? "off" : cls; }
  function vcls(cls)  { return off ? "off" : cls; }

  const planColor = () => {
    if (off) return "off";
    const r = typeof d.avanceReal === "number" && typeof d.avanceTeorico === "number"
      ? d.avanceReal / Math.max(d.avanceTeorico, 1)
      : null;
    if (r === null) return "off";
    if (r >= 0.97) return "green";
    if (r >= 0.90) return "amber";
    return "red";
  };

  const planValue = () => {
    if (typeof d.avanceReal !== "number") return "—";
    const diff = d.avanceReal - (d.avanceTeorico || 0);
    const sign = diff >= 0 ? "+" : "";
    return `${sign}${diff.toFixed(1)}%`;
  };

  return [
    // ---- OEE & COMPONENTES ----
    { section: "OEE" },
    {
      label: "OEE",
      dotClass:   dot(grade(d.oee, 65, 50)),
      valueStr:   fmtPct(d.oee),
      valueClass: vcls(grade(d.oee, 65, 50)),
    },
    {
      label: "Disponibilidad",
      dotClass:   dot(grade(d.disponibilidad, 85, 70)),
      valueStr:   fmtPct(d.disponibilidad),
      valueClass: vcls(grade(d.disponibilidad, 85, 70)),
    },
    {
      label: "Rendimiento",
      dotClass:   dot(grade(d.rendimiento, 75, 60)),
      valueStr:   fmtPct(d.rendimiento),
      valueClass: vcls(grade(d.rendimiento, 75, 60)),
    },
    {
      label: "Calidad",
      dotClass:   dot(grade(d.calidad, 99, 97)),
      valueStr:   fmtPct(d.calidad),
      valueClass: vcls(grade(d.calidad, 99, 97)),
    },

    // ---- PRODUCCIÓN ----
    { section: "PRODUCCIÓN" },
    {
      label: "Cumplimiento del Plan",
      dotClass:   dot(planColor()),
      valueStr:   planValue(),
      valueClass: vcls(planColor()),
    },
    {
      label: "Velocidad vs Meta",
      dotClass:   dot(grade(d.cumplimientoVelocidad, 90, 75)),
      valueStr:   fmtPct(d.cumplimientoVelocidad),
      valueClass: vcls(grade(d.cumplimientoVelocidad, 90, 75)),
    },

    // ---- PAROS ----
    { section: "PAROS" },
    {
      label: "Frecuencia de Paros",
      dotClass:   dot(gradeLower(d.parosPorHoraActual, d.parosPorHoraP75)),
      valueStr:   d.parosPorHoraActual != null
        ? `${d.parosPorHoraActual.toFixed(1)}/hr`
        : "—",
      valueClass: vcls(gradeLower(d.parosPorHoraActual, d.parosPorHoraP75)),
    },
    {
      label: "Microparos (conteo)",
      dotClass:   dot(gradeLower(d.microparosActual, d.microparosP75)),
      valueStr:   d.microparosActual != null ? String(d.microparosActual) : "—",
      valueClass: vcls(gradeLower(d.microparosActual, d.microparosP75)),
    },

    // ---- SETUP ----
    { section: "SETUP" },
    {
      label: "Tiempo de Cambio",
      dotClass:   dot(gradeLower(d.cambioCorridaSeg, d.cambioP75Seg)),
      valueStr:   d.cambioCorridaFmt || "—",
      valueClass: vcls(gradeLower(d.cambioCorridaSeg, d.cambioP75Seg)),
    },
    {
      label: "Tiempo de Ajuste",
      dotClass:   dot(gradeLower(d.ajusteCorridaSeg, d.ajusteP75Seg)),
      valueStr:   d.ajusteCorridaFmt || "—",
      valueClass: vcls(gradeLower(d.ajusteCorridaSeg, d.ajusteP75Seg)),
    },
  ];
}

// ---- Renders ----
function estadoClass(d) {
  if (d.apagada)                             return "apagada";
  if (d.estado === "SIN TRABAJO CARGADO")    return "sintrabajo";
  if ((d.estado || "").toLowerCase() === "corriendo") return "corriendo";
  return "parada";
}

function estadoLabel(d) {
  if (d.apagada)                          return "APAGADA";
  if (d.estado === "SIN TRABAJO CARGADO") return "SIN TRABAJO";
  return (d.estado || "—").toUpperCase();
}

function renderCard(m, d) {
  const indicators = buildIndicators(d);

  const rows = indicators.map(ind => {
    if (ind.section !== undefined) {
      return `<div class="ind-section">${ind.section}</div>`;
    }
    return `
      <div class="ind-row">
        <div class="ind-dot ${ind.dotClass}"></div>
        <div class="ind-label">${ind.label}</div>
        <div class="ind-value ${ind.valueClass}">${ind.valueStr}</div>
      </div>`;
  }).join("");

  return `
    <div class="maq-card" id="card-${m.id}">
      <div class="maq-card-header">
        <div class="maq-card-name">${m.nombre}</div>
        <div class="maq-estado ${estadoClass(d)}">${estadoLabel(d)}</div>
      </div>
      <div class="maq-card-body">${rows}</div>
    </div>`;
}

function renderGrid() {
  const grid = document.getElementById("cmpGrid");
  if (!selected.size) {
    grid.innerHTML = '<div class="cmp-empty">Selecciona al menos una máquina</div>';
    return;
  }

  const activeMachines = MACHINES.filter(m => selected.has(m.id));
  grid.innerHTML = activeMachines.map(m => {
    const d = cache[m.id];
    if (!d) return `<div class="maq-card" id="card-${m.id}"><div class="maq-loading">Cargando ${m.nombre}…</div></div>`;
    return renderCard(m, d);
  }).join("");
}

// ---- Polling ----
async function fetchMachine(id) {
  const r = await fetch(`/api/machine/${id}`, { cache: "no-store" });
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json();
}

async function pollAll() {
  const ids = MACHINES.filter(m => selected.has(m.id)).map(m => m.id);
  if (!ids.length) return;

  await Promise.allSettled(
    ids.map(async id => {
      try {
        cache[id] = await fetchMachine(id);
      } catch (e) {
        // keep stale cache on error
      }
    })
  );

  renderGrid();
  document.getElementById("lastUpdate").textContent =
    "Actualizado: " + new Date().toLocaleTimeString("es-MX");
}

// ---- Filters ----
function buildFilters() {
  const wrap = document.getElementById("machineFilters");
  MACHINES.forEach(m => {
    const btn = document.createElement("button");
    btn.className = "filter-pill active";
    btn.textContent = m.nombre;
    btn.dataset.id = m.id;
    btn.addEventListener("click", () => {
      if (selected.has(m.id)) {
        if (selected.size === 1) return; // keep at least one
        selected.delete(m.id);
        btn.classList.remove("active");
      } else {
        selected.add(m.id);
        btn.classList.add("active");
      }
      renderGrid();
      pollAll();
    });
    wrap.appendChild(btn);
  });
}

// ---- Clock ----
function tickClock() {
  const el = document.getElementById("cmpClock");
  if (el) el.textContent = new Date().toLocaleTimeString("es-MX", { hour: "2-digit", minute: "2-digit" });
}

// ---- Boot ----
buildFilters();
renderGrid();
pollAll();
setInterval(pollAll, POLL_MS);
setInterval(tickClock, 1000);
tickClock();

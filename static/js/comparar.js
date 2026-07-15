// =============================================
//  Comparativo de Máquinas — layout horizontal
// =============================================

const MACHINES = window.MACHINES || [];
const POLL_MS  = 4000;

let selected = new Set(MACHINES.map(m => m.id));
const cache  = {};

// ---- Umbrales ----
function grade(v, greenMin, amberMin = null) {
  if (v === null || v === undefined || isNaN(Number(v))) return "off";
  v = Number(v);
  if (v >= greenMin) return "green";
  if (amberMin !== null && v >= amberMin) return "amber";
  return "red";
}

function gradeLower(actual, threshold) {
  if (actual == null || threshold == null || isNaN(actual) || isNaN(threshold) || threshold === 0) return "off";
  const ratio = actual / threshold;
  if (ratio <= 1.0)  return "green";
  if (ratio <= 1.25) return "amber";
  return "red";
}

// ---- Formato ----
const fmtPct = v => (v == null || isNaN(v)) ? "—" : `${Number(v).toFixed(1)}%`;
const fmtStr = v => v || "—";

function planColor(d) {
  if (!d || d.apagada || d.estado === "SIN TRABAJO CARGADO") return "off";
  const meta  = Number(d.piezasTeoricasAhora);
  const real  = Number(String(d.cantidadTurno || "").replace(/,/g, ""));
  if (!meta || isNaN(real)) return "off";
  const pct = (real - meta) / meta * 100;
  if (pct >= -3)  return "green";
  if (pct >= -10) return "amber";
  return "red";
}

function planValue(d) {
  if (!d) return "—";
  const meta = Number(d.piezasTeoricasAhora);
  const real = Number(String(d.cantidadTurno || "").replace(/,/g, ""));
  if (!meta || isNaN(real)) return "—";
  const pct = (real - meta) / meta * 100;
  return (pct >= 0 ? "+" : "") + pct.toFixed(1) + "%";
}

// ---- Definición de filas ----
// Cada entrada: { type:"section", label } o { type:"ind", label, dot(d), val(d), vcls(d) }
function buildRowDefs() {
  return [
    { type: "section", label: "OEE" },
    {
      type:"ind", label:"OEE",
      dot: d => d.apagada ? "off" : grade(d.oee, 65, 50),
      val: d => fmtPct(d.oee),
      vcls: d => d.apagada ? "off" : grade(d.oee, 65, 50),
    },
    {
      type:"ind", label:"Disponibilidad",
      dot: d => d.apagada ? "off" : grade(d.disponibilidad, 85, 70),
      val: d => fmtPct(d.disponibilidad),
      vcls: d => d.apagada ? "off" : grade(d.disponibilidad, 85, 70),
    },
    {
      type:"ind", label:"Rendimiento",
      dot: d => d.apagada ? "off" : grade(d.rendimiento, 75, 60),
      val: d => fmtPct(d.rendimiento),
      vcls: d => d.apagada ? "off" : grade(d.rendimiento, 75, 60),
    },
    {
      type:"ind", label:"Calidad",
      dot: d => d.apagada ? "off" : grade(d.calidad, 99, 97),
      val: d => fmtPct(d.calidad),
      vcls: d => d.apagada ? "off" : grade(d.calidad, 99, 97),
    },

    { type: "section", label: "PRODUCCIÓN" },
    {
      type:"ind", label:"Cumplimiento del Plan",
      dot: d => planColor(d),
      val: d => planValue(d),
      vcls: d => planColor(d),
    },
    {
      type:"ind", label:"Velocidad vs Meta",
      dot: d => d.apagada ? "off" : grade(d.cumplimientoVelocidad, 90, 75),
      val: d => fmtPct(d.cumplimientoVelocidad),
      vcls: d => d.apagada ? "off" : grade(d.cumplimientoVelocidad, 90, 75),
    },

    { type: "section", label: "PAROS" },
    {
      type:"ind", label:"Frecuencia de Paros",
      dot: d => d.apagada ? "off" : gradeLower(d.parosPorHoraActual, d.parosPorHoraP75),
      val: d => d.parosPorHoraActual != null ? `${Number(d.parosPorHoraActual).toFixed(1)}/hr` : "—",
      vcls: d => d.apagada ? "off" : gradeLower(d.parosPorHoraActual, d.parosPorHoraP75),
    },
    {
      type:"ind", label:"Microparos (conteo)",
      dot: d => d.apagada ? "off" : gradeLower(d.microparosActual, d.microparosP75),
      val: d => d.microparosActual != null ? String(d.microparosActual) : "—",
      vcls: d => d.apagada ? "off" : gradeLower(d.microparosActual, d.microparosP75),
    },

    { type: "section", label: "SETUP" },
    {
      type:"ind", label:"Tiempo de Cambio",
      dot: d => d.apagada ? "off" : gradeLower(d.cambioCorridaSeg, d.cambioP75Seg),
      val: d => fmtStr(d.cambioCorridaFmt),
      vcls: d => d.apagada ? "off" : gradeLower(d.cambioCorridaSeg, d.cambioP75Seg),
    },
    {
      type:"ind", label:"Tiempo de Ajuste",
      dot: d => d.apagada ? "off" : gradeLower(d.ajusteCorridaSeg, d.ajusteP75Seg),
      val: d => fmtStr(d.ajusteCorridaFmt),
      vcls: d => d.apagada ? "off" : gradeLower(d.ajusteCorridaSeg, d.ajusteP75Seg),
    },
  ];
}

// ---- Estado ----
function estadoClass(d) {
  if (!d) return "";
  if (d.apagada) return "apagada";
  if (d.estado === "SIN TRABAJO CARGADO") return "sintrabajo";
  if ((d.estado || "").toLowerCase() === "corriendo") return "corriendo";
  return "parada";
}

function estadoLabel(d) {
  if (!d) return "—";
  if (d.apagada) return "APAGADA";
  if (d.estado === "SIN TRABAJO CARGADO") return "SIN TRABAJO";
  return (d.estado || "—").toUpperCase();
}

// ---- Render tabla ----
function renderTable() {
  const wrap = document.getElementById("cmpWrap");
  const activeMachines = MACHINES.filter(m => selected.has(m.id));

  if (!activeMachines.length) {
    wrap.innerHTML = '<div class="cmp-empty">Selecciona al menos una máquina</div>';
    return;
  }

  const rows = buildRowDefs();
  const colCount = activeMachines.length;

  // --- thead: fila de máquinas ---
  const thMachines = activeMachines.map(m => {
    const d = cache[m.id];
    const eCls = d ? estadoClass(d) : "";
    const eLbl = d ? estadoLabel(d) : "—";
    return `<th class="col-maq">
      <div class="maq-col-name">${m.nombre}</div>
      <div class="maq-estado ${eCls}">${eLbl}</div>
    </th>`;
  }).join("");

  // --- tbody ---
  const bodyRows = rows.map(row => {
    if (row.type === "section") {
      return `<tr class="row-section">
        <td class="col-label">${row.label}</td>
        <td colspan="${colCount}"></td>
      </tr>`;
    }

    const cells = activeMachines.map(m => {
      const d = cache[m.id];
      if (!d) return `<td><div class="ind-cell"><div class="ind-rect off">—</div></div></td>`;
      const cls    = row.vcls(d);
      const valStr = row.val(d);
      return `<td>
        <div class="ind-cell">
          <div class="ind-rect ${cls}">${valStr}</div>
        </div>
      </td>`;
    }).join("");

    return `<tr class="row-ind">
      <td class="col-label">${row.label}</td>
      ${cells}
    </tr>`;
  }).join("");

  wrap.innerHTML = `
    <table class="cmp-table">
      <colgroup>
        <col class="col-label">
        ${activeMachines.map(() => '<col class="col-maq">').join("")}
      </colgroup>
      <thead>
        <tr class="row-maq-header">
          <th class="col-label"></th>
          ${thMachines}
        </tr>
      </thead>
      <tbody>${bodyRows}</tbody>
    </table>`;
}

// ---- Polling ----
async function pollAll() {
  const ids = MACHINES.filter(m => selected.has(m.id)).map(m => m.id);
  if (!ids.length) return;

  await Promise.allSettled(ids.map(async id => {
    try {
      const r = await fetch(`/api/machine/${id}`, { cache: "no-store" });
      if (!r.ok) throw new Error();
      cache[id] = await r.json();
    } catch (_) {}
  }));

  renderTable();
  document.getElementById("lastUpdate").textContent =
    "Actualizado: " + new Date().toLocaleTimeString("es-MX");
}

// ---- Filtros ----
function buildFilters() {
  const wrap = document.getElementById("machineFilters");
  MACHINES.forEach(m => {
    const btn = document.createElement("button");
    btn.className = "filter-pill active";
    btn.textContent = m.nombre;
    btn.dataset.id = m.id;
    btn.addEventListener("click", () => {
      if (selected.has(m.id)) {
        if (selected.size === 1) return;
        selected.delete(m.id);
        btn.classList.remove("active");
      } else {
        selected.add(m.id);
        btn.classList.add("active");
      }
      renderTable();
      pollAll();
    });
    wrap.appendChild(btn);
  });
}

// ---- Reloj ----
function tickClock() {
  const el = document.getElementById("cmpClock");
  if (el) el.textContent = new Date().toLocaleTimeString("es-MX", { hour: "2-digit", minute: "2-digit" });
}

// ---- Boot ----
buildFilters();
renderTable();
pollAll();
setInterval(pollAll, POLL_MS);
setInterval(tickClock, 1000);
tickClock();

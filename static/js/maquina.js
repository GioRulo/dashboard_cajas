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
    const res = await fetch(`/api/machine/${machineId}`);
    const m = await res.json();

    const estadoDiv = document.getElementById("estado");

    // Estado
    estadoDiv.className = "estado";
    if (m.estado === "Corriendo") {
      estadoDiv.textContent = "CORRIENDO";
      estadoDiv.classList.add("corriendo");
    } else {
      estadoDiv.textContent = m.estado.toUpperCase();
      estadoDiv.classList.add("parada");
    }

    // Métricas principales
    document.getElementById("horaInicio").textContent = m.horaInicio;
    document.getElementById("cantidad").textContent = m.cantidad;
    document.getElementById("velocidad").textContent = m.velocidadPiezasPorHora;
    document.getElementById("tiempoMuerto").textContent = m.tiempoMuerto;

    // Barras de progreso
    document.getElementById("avanceRealLabel").textContent = m.avanceReal;
    document.getElementById("avanceReal").style.width = m.avanceReal + "%";

    document.getElementById("avanceTeoricoLabel").textContent = m.avanceTeorico;
    document.getElementById("avanceTeorico").style.width = m.avanceTeorico + "%";

    document.getElementById("avanceTurnoLabel").textContent = m.avanceRealTurno;
    document.getElementById("avanceTurno").style.width = m.avanceRealTurno + "%";

    // 🔵 OEE Circular
    document.getElementById("oeeValue").textContent = m.oee + "%";
    document.querySelector(".circle").style.strokeDasharray = `${m.oee}, 100`;

    // KPIs
    document.getElementById("disponibilidad").textContent = m.disponibilidad;
    document.getElementById("rendimiento").textContent = m.rendimiento;
    document.getElementById("calidad").textContent = m.calidad;

  } catch (err) {
    console.error("Error al cargar datos de la máquina:", err);
  }
}

loadMachineData();
loadStatus();
setInterval(loadMachineData, 3000);
setInterval(loadStatus, 2000);

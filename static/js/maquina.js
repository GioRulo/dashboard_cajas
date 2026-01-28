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

// Actualiza cada 3 segundos
loadMachineData();
setInterval(loadMachineData, 3000);


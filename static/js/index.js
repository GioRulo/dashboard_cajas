async function loadData() {
  try {
    const res = await fetch("/api/data");
    const machines = await res.json();
    const container = document.getElementById("cards");
    container.innerHTML = "";

    machines.forEach(m => {
      const machineUrl = `/mach${m.id}`;
      let cardHTML = `<div class="card">`;

      // 🟥 Apagada
      if (m.apagada) {
        cardHTML += `
          <h2><a href="${machineUrl}" style="color:#D9B300;text-decoration:underline;">${m.nombre}</a></h2>
          <div class="apagada">🔌 MAQUINA APAGADA</div>
        </div>`;
        container.innerHTML += cardHTML;
        return;
      }

      // 🟥 Sin trabajo cargado
      if (m.estado === "SIN TRABAJO CARGADO") {
        cardHTML += `
          <h2><a href="${machineUrl}" style="color:#D9B300;text-decoration:underline;">${m.nombre}</a></h2>
          <div class="sin-trabajo">🚫 SIN TRABAJO CARGADO</div>
        </div>`;
        container.innerHTML += cardHTML;
        return;
      }

      // 🟩 Estado
      const estadoClass = m.estado === "Corriendo" ? "corriendo" : "parada";

      // 🟡 Tarjeta normal
      cardHTML += `
        <div class="estado ${estadoClass}">${m.estado}</div>
        <h2><a href="${machineUrl}" style="color:#D9B300;text-decoration:underline;">${m.nombre}</a></h2>

        <div class="data-row"><span class="data-label">Cantidad Fabricada:</span><span class="data-value">${m.cantidad}</span></div>
        <div class="data-row"><span class="data-label">Cambios:</span><span class="data-value">${m.Trabajos}</span></div>
        <div class="data-row"><span class="data-label">Hora Inicio:</span><span class="data-value">${m.horaInicio}</span></div>
        <div class="data-row"><span class="data-label">Tiempo Muerto:</span><span class="data-value">${m.tiempoMuerto}</span></div>
        <div class="data-row"><span class="data-label">Velocidad Piezas/Hora:</span><span class="data-value">${m.velocidadPiezasPorHora}</span></div>

        <div class="progress-label">Avance Corrida actual: ${m.avanceReal}%</div>
        <div class="progress-container"><div class="progress-real" style="width:${m.avanceReal}%"></div></div>

        <div class="progress-label">Avance Teórico: ${m.avanceTeorico}%</div>
        <div class="progress-container"><div class="progress-teorico" style="width:${m.avanceTeorico}%"></div></div>

        <div class="progress-label">Avance Real Turno: ${m.avanceRealTurno}%</div>
        <div class="progress-container"><div class="progress-shift" style="width:${m.avanceRealTurno}%"></div></div>

        <div class="progress-label">OEE: ${m.oee}%</div>
        <div class="progress-container"><div class="progress-real" style="width:${m.oee}%"></div></div>

        <div class="data-row"><span class="data-label">Disponibilidad:</span><span class="data-value">${m.disponibilidad}%</span></div>
        <div class="data-row"><span class="data-label">Rendimiento:</span><span class="data-value">${m.rendimiento}%</span></div>
        <div class="data-row"><span class="data-label">Calidad:</span><span class="data-value">${m.calidad}%</span></div>
      </div>`;

      container.innerHTML += cardHTML;
    });
  } catch (err) {
    console.error("Error al cargar datos del dashboard:", err);
  }
}

loadData();
setInterval(loadData, 5000);

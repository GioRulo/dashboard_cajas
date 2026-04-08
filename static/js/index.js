let STATUS = null;

async function loadStatus() {
  try {
    const res = await fetch("/api/status", { cache: "no-store" });
    const s = await res.json();

    const dot = document.getElementById("sysDot");
    if (!dot) return;

    const cls = (s.semaforo || "GRIS").toLowerCase();
    dot.className = "sys-dot " + cls;

    // Tooltip con cache, latencia e IP pública
    const ip = s.public_ip || "desconocida";
    dot.title = `${s.semaforo} · cache ${s.cache_age_seconds}s · ${s.last_update_latency_ms}ms · ${s.reason || ""} · (${ip})`;
  } catch {
    const dot = document.getElementById("sysDot");
    if (dot) {
      dot.className = "sys-dot gris";
      dot.title = "STATUS OFFLINE";
    }
  }
}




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

async function tick() {
  await loadStatus(); // primero status
  await loadData();   // luego data
}

function updateClock() {
  const el = document.getElementById("sysTime");
  if (!el) return;
  const now = new Date();
  const hh = String(now.getHours()).padStart(2, "0");
  const mm = String(now.getMinutes()).padStart(2, "0");
  el.textContent = `${hh}:${mm}`;
}

tick();
updateClock();
setInterval(updateClock, 10000); // actualiza cada 10s (precisión hh:mm)
setInterval(loadStatus, 2000);   // refresca semáforo
setInterval(loadData, 5000);     // refresca máquinas

// ── Config gear modal ──────────────────────────────────
(function () {
  const gearBtn   = document.getElementById("btnCfgGear");
  const modal     = document.getElementById("cfgModal");
  const passInput = document.getElementById("cfgPassInput");
  const errEl     = document.getElementById("cfgModalErr");
  const cancelBtn = document.getElementById("btnCfgCancel");
  const okBtn     = document.getElementById("btnCfgOk");

  if (!gearBtn || !modal) return;

  function openModal() {
    passInput.value = "";
    errEl.textContent = "";
    modal.style.display = "flex";
    setTimeout(() => passInput.focus(), 60);
  }

  function closeModal() {
    modal.style.display = "none";
  }

  async function doLogin() {
    const pw = passInput.value;
    if (!pw) { errEl.textContent = "Ingresa la contraseña"; return; }
    errEl.textContent = "";
    okBtn.disabled = true;
    try {
      const res = await fetch("/api/config/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password: pw }),
      });
      const data = await res.json();
      if (data.ok) {
        closeModal();
        window.location.href = "/config";
      } else {
        errEl.textContent = data.error || "Contraseña incorrecta";
        passInput.value = "";
        passInput.focus();
      }
    } catch (e) {
      errEl.textContent = "Error de red";
    }
    okBtn.disabled = false;
  }

  gearBtn.addEventListener("click", openModal);
  cancelBtn.addEventListener("click", closeModal);
  okBtn.addEventListener("click", doLogin);
  passInput.addEventListener("keydown", (e) => { if (e.key === "Enter") doLogin(); });

  modal.addEventListener("click", (e) => { if (e.target === modal) closeModal(); });
})();
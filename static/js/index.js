let STATUS = null;

const MACHINE_ROUTES = { 1: "/miniline", 2: "/midline", 3: "/dro", 5: "/trasline" };
function machineUrl(id) {
  return MACHINE_ROUTES[id] || `/mach${id}`;
}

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

    // Populate slideshow machine selector (first load only)
    if (typeof window._ssPopulateMachines === "function") {
      window._ssPopulateMachines(machines);
      window._ssPopulateMachines = null; // run once
    }

    machines.forEach(m => {
      const url = machineUrl(m.id);
      let cardHTML = `<div class="card">`;

      // 🟥 Apagada
      if (m.apagada) {
        cardHTML += `
          <h2><a href="${url}" style="color:#F5A623;text-decoration:underline;">${m.nombre}</a></h2>
          <div class="apagada">🔌 MAQUINA APAGADA</div>
        </div>`;
        container.innerHTML += cardHTML;
        return;
      }

      // 🟥 Sin trabajo cargado
      if (m.estado === "SIN TRABAJO CARGADO") {
        cardHTML += `
          <h2><a href="${url}" style="color:#F5A623;text-decoration:underline;">${m.nombre}</a></h2>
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
        <h2><a href="${url}" style="color:#F5A623;text-decoration:underline;">${m.nombre}</a></h2>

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

// ── Slideshow ──────────────────────────────────────────
(function () {
  const SS_KEY   = "ss_active";
  const INT_KEY  = "ss_interval";
  const MACH_KEY = "ss_machines";
  const IDX_KEY  = "ss_index";

  let _allMachines = [];   // populated when loadData runs
  let _ssTimer     = null;
  let _ssRemaining = 0;

  // ── Restore state from sessionStorage ──
  const toggle   = document.getElementById("ssToggle");
  const intInput = document.getElementById("ssInterval");
  const cdWrap   = document.getElementById("ssCountdown");
  const nextTxt  = document.getElementById("ssNextTxt");
  const fillEl   = document.getElementById("ssFill");
  const countEl  = document.getElementById("ssCount");
  const stopBtn  = document.getElementById("ssStop");

  const storedInterval = sessionStorage.getItem(INT_KEY);
  if (storedInterval) intInput.value = storedInterval;

  // ── Helpers ──
  function getSelected() {
    return [...document.querySelectorAll(".ss-mach-cb:checked")]
      .map(cb => ({ id: Number(cb.value), nombre: cb.dataset.nombre }));
  }

  function saveInterval() {
    sessionStorage.setItem(INT_KEY, intInput.value);
  }

  function updateDropLabel() {
    const sel = getSelected();
    const lbl = document.getElementById("ssDropLabel");
    if (!lbl) return;
    if (sel.length === 0)               lbl.textContent = "Sin máquinas";
    else if (sel.length === _allMachines.length) lbl.textContent = "Todas las máquinas";
    else                                lbl.textContent = `${sel.length} máquina${sel.length > 1 ? "s" : ""}`;
  }

  function stopSlideshow() {
    clearInterval(_ssTimer);
    _ssTimer = null;
    sessionStorage.setItem(SS_KEY, "0");
    toggle.checked = false;
    cdWrap.style.display = "none";
  }

  function startCountdown(machines, index) {
    clearInterval(_ssTimer);
    const interval = Math.max(3, parseInt(intInput.value, 10) || 15);
    const nextIdx  = (index + 1) % machines.length;
    const nextMach = machines[nextIdx];

    nextTxt.textContent  = `▶ ${nextMach.nombre}`;
    cdWrap.style.display = "flex";

    _ssRemaining = interval;
    countEl.textContent  = `${_ssRemaining}s`;
    // reset fill then start
    fillEl.style.transition = "none";
    fillEl.style.width = "0%";
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        fillEl.style.transition = `width ${interval - 1}s linear`;
        fillEl.style.width = "100%";
      });
    });

    _ssTimer = setInterval(() => {
      _ssRemaining--;
      countEl.textContent = `${_ssRemaining}s`;
      if (_ssRemaining <= 0) {
        clearInterval(_ssTimer);
        sessionStorage.setItem(IDX_KEY, String(nextIdx));
        window.location.href = machineUrl(nextMach.id);
      }
    }, 1000);
  }

  function startSlideshow() {
    const machines = getSelected();
    if (machines.length === 0) {
      toggle.checked = false;
      return;
    }
    const interval = Math.max(3, parseInt(intInput.value, 10) || 15);
    sessionStorage.setItem(SS_KEY,   "1");
    sessionStorage.setItem(INT_KEY,  String(interval));
    sessionStorage.setItem(MACH_KEY, JSON.stringify(machines));
    sessionStorage.setItem(IDX_KEY,  "0");
    // Navigate immediately to first machine
    window.location.href = machineUrl(machines[0].id);
  }

  // ── Restore if we came back from a machine page with slideshow still on ──
  if (sessionStorage.getItem(SS_KEY) === "1") {
    toggle.checked = true;
    const machines = JSON.parse(sessionStorage.getItem(MACH_KEY) || "[]");
    const idx      = parseInt(sessionStorage.getItem(IDX_KEY) || "0", 10);
    if (machines.length > 0) startCountdown(machines, idx - 1 < 0 ? machines.length - 1 : idx - 1);
  }

  // ── Toggle ──
  toggle.addEventListener("change", () => {
    if (toggle.checked) startSlideshow();
    else stopSlideshow();
  });

  // ── Interval change ──
  intInput.addEventListener("change", saveInterval);

  // ── Stop button ──
  if (stopBtn) stopBtn.addEventListener("click", stopSlideshow);

  // ── Dropdown open/close ──
  const dropBtn   = document.getElementById("ssDropBtn");
  const dropPanel = document.getElementById("ssDropPanel");
  dropBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    const open = dropPanel.style.display !== "none";
    dropPanel.style.display = open ? "none" : "block";
  });
  document.addEventListener("click", (e) => {
    if (!document.getElementById("ssDrop").contains(e.target))
      dropPanel.style.display = "none";
  });

  // ── Select all / none ──
  document.getElementById("ssSelAll").addEventListener("click", () => {
    document.querySelectorAll(".ss-mach-cb").forEach(cb => cb.checked = true);
    updateDropLabel();
  });
  document.getElementById("ssSelNone").addEventListener("click", () => {
    document.querySelectorAll(".ss-mach-cb").forEach(cb => cb.checked = false);
    updateDropLabel();
  });

  // ── Populate machine list (called after loadData) ──
  window._ssPopulateMachines = function(machines) {
    _allMachines = machines;
    const list = document.getElementById("ssMachineList");
    if (!list) return;

    // Restore checked state from sessionStorage
    const stored = JSON.parse(sessionStorage.getItem(MACH_KEY) || "[]");
    const storedIds = new Set(stored.map(m => m.id));

    list.innerHTML = "";
    machines.forEach(m => {
      const row   = document.createElement("div");
      row.className = "ss-machine-row";
      const cb    = document.createElement("input");
      cb.type     = "checkbox";
      cb.className = "ss-mach-cb";
      cb.value    = m.id;
      cb.id       = `ss_cb_${m.id}`;
      cb.dataset.nombre = m.nombre;
      // Default: check if in stored list, or check all if no list stored
      cb.checked  = storedIds.size > 0 ? storedIds.has(m.id) : true;
      cb.addEventListener("change", updateDropLabel);
      const lbl   = document.createElement("label");
      lbl.htmlFor = cb.id;
      lbl.textContent = m.nombre;
      row.appendChild(cb);
      row.appendChild(lbl);
      list.appendChild(row);
    });
    updateDropLabel();
  };
})();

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
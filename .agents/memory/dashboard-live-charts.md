---
name: Live dashboard chart & metric stability (trasline/dro screens)
description: Why per-poll dashboard values looked "jumpy" and the rules to keep them stable
---
The /trasline and /dro screens accumulate history client-side (no time-series in the API) and poll /api/machine/<id> every 4s. Stability rules learned:
- **Charts must use a FIXED (or sticky) Y scale.** Recomputing max from the current window every poll makes every bar/line rescale each frame → looks like constant jumping. Velocity bars use meta*1.15; plan line uses a sticky ceiling that grows but never shrinks (max of seen actual/meta *1.1) + clamp y to frame.
- **ETA / "tiempo restante" must use velocidadPromedioCorridaRaw (cumulative corrida average), NOT velocidadRolling.** velocidadRolling is a short sliding-window derivative that swings ±10% every poll.
- **"1 paro cada X min" (=60/parosPorHora) drifts down every second** because parosPorHora's denominator (elapsed productive time) grows continuously. Round to whole minutes to hide the sub-minute drift.
- **Scope mismatch bug (still open, data-limited):** "Tiempo Perdido Hoy" mixes shift-scoped tiempoMuerto (totalMuertoSeg) with corrida-scoped microparos (tiempoMicroparosActualSeg) and setup (cambioAjusteCorridaSeg). At each cambio de modelo the corrida values reset while the shift total doesn't → the microparos/otros slices jump (this is the user-reported "370→263" swing). Proper fix needs shift-scoped breakdown from backend SQL.
- Duration formatting: MM can exceed 60, so use a real HH:MM:SS formatter — never prefix "00:" onto an MM:SS string.

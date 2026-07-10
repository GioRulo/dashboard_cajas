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

## Unified /monitor page (replaces per-machine screens)
The per-machine TV screens are now ONE page (`templates/monitor.html` + `static/js/monitor.js`, shares `static/css/trasline.css`). Route `/monitor?maquina=<id>` with a header `<select>` filter; old `/trasline` and `/dro` 302-redirect to it. Do NOT recreate separate per-machine templates/JS — they drift out of sync (that was the whole reason for consolidating).
- Branding is dynamic from the API `nombre` field; sub-label map is client-side (SUB_LABELS: 5→TRANSFORMADORA, 3→IMPRESORA, default MÁQUINA).
- On machine switch: reset client history (velHistory/planHistory/planCeiling) or charts carry over across machines.
- Guard polls against out-of-order responses: capture reqMid=MID before fetch, bail if reqMid!==MID before rendering — otherwise a slow response for the previous machine renders on the new one.
- Inject server lists into templates with Jinja `|tojson`, never `|safe` on a json.dumps string (XSS via DB-sourced names).

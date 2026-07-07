---
name: Dashboard frontend gotchas
description: Non-obvious frontend/serving pitfalls for the Industrial Production Dashboard (Flask/waitress + vanilla JS machine detail page)
---

## Waitress does not hot-reload templates/static
Flask runs under waitress with debug=False, so edits to `templates/` or `static/`
are NOT picked up until the `Start application` workflow is restarted.
**How to apply:** after editing HTML/CSS/JS, always (1) bump the cache-buster
query param on the asset (e.g. `maquina.js?v=YYYYMMDDx` in `templates/maquina.html`),
AND (2) restart the workflow. Also note the DB tunnel takes ~50s to reconnect on
boot before `/api/machine/<id>` returns real data — wait before screenshotting.

## flex-basis is interpreted as HEIGHT in a column flex container
`flex: 0 0 14vw` on a child inside a `flex-direction: column` parent sets its
*height* (main axis), not width — caused a big blank gap in the Setup panel.
**Why:** flex-basis follows the main axis, which is vertical in a column layout.
**How to apply:** for width control inside a column container use
`flex: none; width: 100%` instead of a flex-basis shorthand.

## Idle machines return null KPI fields — don't coerce null→0
For a machine with estado "SIN TRABAJO CARGADO", the backend returns `null` for
metrics like `cumplimientoNeto` / `cumplimientoVelocidad` / `muestrasP75`.
Coercing these with `Number(x ?? 0)` makes panels look permanently stuck (e.g.
Cumplimiento froze at red 0.0%).
**How to apply:** detect no-data explicitly (`x == null`) and render a neutral
state — show `--` and use the neutral gold styling (`level = "none"`, gold
`#D9B300` / `rgba(217,179,0,0.45)`), matching the Microparos/Paros panels. Panel
color state pattern: low=red rgba(255,59,48,.85), medium=orange rgba(255,159,10,.85),
high=green rgba(0,255,0,.85), none=gold. Border+boxShadow glow+title gradient are
all driven off the same `level` string per panel.

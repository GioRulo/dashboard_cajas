---
name: Dashboard frontend gotchas
description: Non-obvious frontend/serving pitfalls for the Industrial Production Dashboard (Flask/waitress + vanilla JS machine detail page)
---

## Waitress does not hot-reload templates/static
Flask runs under waitress with debug=False, so edits to `templates/` or `static/`
are NOT picked up until the `Start application` workflow is restarted.
**How to apply:** after editing HTML/CSS/JS, always restart the workflow. The DB
tunnel takes ~50s to reconnect on boot before `/api/machine/<id>` returns real
data — wait before screenshotting.

## Browser/iframe stale-cache is handled server-side (no-cache headers)
An `after_request` handler in app.py forces `Cache-Control: no-store,...` on
text/html, javascript and text/css responses (media untouched). Before this,
the canvas preview iframe kept serving OLD maquina.js and users saw stale panel
colors/values (e.g. a red-worthy panel stuck on gold) even after fixes shipped.
**Why:** the preview iframe does not auto-reload and aggressively cached assets;
cache-buster query bumps alone were unreliable.
**How to apply:** trust the fresh render (a screenshot loads uncached). If a user
reports stale UI, they may just need a hard refresh — the server no longer serves
cacheable HTML/JS/CSS, so you rarely need cache-buster bumps anymore.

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

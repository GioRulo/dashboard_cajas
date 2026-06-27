---
name: AI ticker numeric guidance
description: How the per-machine AI supervisor ticker must surface dashboard-computed numbers reliably
---

# AI supervisor ticker — numeric guidance

The per-machine AI ticker (ai_loop in app.py) must tell the operator the exact
required speed already computed by the dashboard, plus the main run problem + an action.

## Rule: enforce computed numbers deterministically, never prompt-only
**Why:** Asking the LLM to repeat a number "tal cual" is not reliable — it silently
altered the value (e.g. 6,571 → 6,595) and even invented speeds in the not-achievable
case. Prompt instructions alone do not guarantee a verbatim figure.
**How to apply:** Build the numeric clause in Python from the SAME machine snapshot,
prepend it to the model output before caching, and instruct the model NOT to mention
that number at all (it only writes the problem + action). The model handles prose; code
owns the figures.

## Which field is the "required speed"
`velNecesaria`/`velNecesariaFmt` = minimum speed (piezas/hora) for the REMAINING pieces
of the run to beat P75 by 5% (gated by `velNecAlcanzable`). This is the panel's
"Nec. P75+5%". When not achievable, use `velocidadMaxRaw` (machine real max in pzas/hora,
= velocidadMax * pzaGolpe). Do NOT use `velocidadObjetivo` — the model tended to grab it
instead of velNecesaria.

## Expected cache-vs-live drift (not a bug)
AI messages are cached and refresh on the ai_loop interval (default 600s); KPIs/velNecesaria
recompute every ~4s. So a freshly-fetched /api/machine value can differ slightly from the
number baked into the cached /api/ai text. The figure is exact at generation time.

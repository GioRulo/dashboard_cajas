---
name: AI supervisor ticker content contract
description: What the per-machine AI ticker message must say, and how "corrida anterior" data is derived
---

## The AI ticker must give operational recommendations (do NOT forbid them)
The per-machine "IA Supervisor" ticker (ai_loop in app.py) must speak DIRECTLY to
the operator with three things, in order:
1. An ESTABILIDAD MÁQUINA breakdown: each component scoring <80 (paros count,
   minutos perdidos, microparos, velocidad inestable) with numbers, precomputed
   in Python; if all good → say machine is stable and can raise speed, else →
   recommend adjusting the machine.
2. A VELOCITY direction only — SUBIR / BAJAR / MANTENER — with the comparativo
   promedio actual vs META. NEVER dictate an exact speed number as an order
   (policy changed again 2026-07-20: exact "corre a X pzas/hr" is forbidden;
   direction is precomputed in Python: estab issues → bajar/mantener + ajustar,
   actual<META → subir, else mantener).
3. A PAROS/HORA comparison of the current run vs the PREVIOUS run, citing the
   numeric delta and stating MEJORA (fewer stops) or EMPEORA (more stops).

The local fallback (used when the model returns empty) must cover the same three
points, and the hard length cap (MAX_LEN) must match the limit stated in the
prompt (both 300 chars) — keep them in lockstep.

**Why:** the content policy flip-flopped. An earlier request had us STRIP a
deterministic speed clause and forbid all operational/physical instructions
("pon la máquina a…"), making the AI purely analytical. The user then reversed
this and explicitly wants operational speed recommendations back.
**How to apply:** do not reintroduce "no operational advice" rules in the prompt.
Keep velocity recommendation + current-vs-previous paros comparison as the core.

## "Corrida anterior" (previous run) paros/hora derivation
Previous-run paros/hora = the completed run with the highest `idCorrida` among the
last-10 P75 history rows (Historico10 CTE), exposed as `parosPorHoraAnterior`;
`parosPorHoraDelta = actual - anterior` (negative = improvement, fewer stops).
The active run is excluded from that history (fechaFin IS NOT NULL), so the max
idCorrida row is genuinely the prior run. LLMs are bad at arithmetic, so the delta
and MEJORA/EMPEORA trend are precomputed in Python and fed to the prompt + fallback.

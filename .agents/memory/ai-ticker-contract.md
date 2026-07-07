---
name: AI supervisor ticker content contract
description: What the per-machine AI ticker message must say, and how "corrida anterior" data is derived
---

## The AI ticker must give operational recommendations (do NOT forbid them)
The per-machine "IA Supervisor" ticker (ai_loop in app.py) must speak DIRECTLY to
the operator with two things, in order:
1. A concrete VELOCITY recommendation (piezas/hora) to reach the target speed —
   uses the precomputed `velNecesariaFmt` (velocidad requerida).
2. A PAROS/HORA comparison of the current run vs the PREVIOUS run, citing the
   numeric delta and stating MEJORA (fewer stops) or EMPEORA (more stops).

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

---
name: Paros/Hora denominator convention
description: All Paros/Hora variants must share the same productive-time denominator
---
Rule: Paros/Hora (actual, P75/anterior histórico, benchmark) = num paros producción × 3600 ÷ tiempo productivo real, where tiempo productivo = elapsed − comida (capped 30 min) − cambio+ajuste − tiempo muerto de paros producción. Minimum denominator 60s, else return 0.
**Why:** An earlier version mixed denominators (some excluded comida, benchmark excluded nothing), making actual vs P75/benchmark comparisons biased; architect flagged it and user requires comparable rates.
**How to apply:** Any new Paros/Hora variant or change to one path must be mirrored in all three (historical SQL TMAgg, current-run calc, benchmark helper) with the identical exclusions and 60s threshold.

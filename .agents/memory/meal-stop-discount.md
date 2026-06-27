---
name: Meal stop (paro de comida) discount policy
description: How meal-break time is exempted from machine speed and OEE/desempeño calculations
---

# Paro de comida — discount policy

The meal stop must not penalize machine speeds or performance (desempeño/OEE).

## Rule (user-approved): cap at 30 minutes, not fixed
Discount the ACTUAL logged meal time, capped at 30 min. If the meal was shorter,
discount only the real time; if longer, exempt only 30 min (the excess still counts).
**Why:** Official meal break is 30 min. A fixed "always 30 when any meal exists" was
rejected because it inflates metrics when the real stop was shorter. User explicitly
chose the cap over the fixed-30 replacement.
**How to apply:** Cap both the run-level and shift-level meal seconds with min(actual, 1800).
Run-level feeds run velocities and the AI required-speed; shift-level feeds downtime → OEE
availability. Apply the cap once, before the values flow into those formulas, to avoid
double-discounting.

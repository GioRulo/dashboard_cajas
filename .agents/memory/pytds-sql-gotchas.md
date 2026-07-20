---
name: pytds SQL gotchas
description: Placeholder style, timezone, and collation pitfalls when querying the Azure SQL plant DB via pytds
---

- **Placeholders:** pytds only supports pyformat (`%s`), never `?`. A `?` with params raises "not all arguments converted" — if wrapped in a bare except it silently returns fallback values. Escape literal `%` in SQL (e.g. `LIKE 'producci%%'`) or pytds formatting breaks.
- **Timezone:** `Produccion.TiemposMuertos.FechaInicio/FechaFin` are stored in plant local time (UTC−6, Mexico, no DST) while `GETDATE()` on Azure SQL is UTC. For any "now" compared to those columns use `CAST(SYSDATETIMEOFFSET() AT TIME ZONE 'Central Standard Time (Mexico)' AS DATETIME)`.
- **Collation:** DB collation is accent-SENSITIVE (`ignore_accent=False`). `'produccion'` ≠ `'Producción'`; match with `LIKE N'producci%%'` or exact accented literal.
- **Why:** all three caused the Estabilidad panel to silently report perfect 100 scores (paros query returned zeros for months).
- **How to apply:** any new SQL against this DB — check placeholder style, "now" source, and accented paro names; never swallow exceptions without logging.

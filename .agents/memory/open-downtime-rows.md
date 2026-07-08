---
name: Open downtime rows in TiemposMuertos
description: How to detect and count the currently-active paro (open stop) in Azure SQL
---
Rule: An open (in-progress) paro in Produccion.TiemposMuertos is NOT FechaFin IS NULL — the row is written with FechaFin = FechaInicio and TiempoMuerto = 0, and only updated at close. The active paro is the row whose idTM = HistorialTurnos.idTM of the open turno (TA.idTM in snapshot SQL). Its running duration = DATEDIFF(SECOND, FechaInicio, GETDATE()).
**Why:** Paros/Hora on DRO drifted down during an open Cambio de modelo because elapsed grew but nothing was subtracted from productive time (open stop counted as 0s).
**How to apply:** Any SQL summing TiempoMuerto for live/corriente values must add the active row's GETDATE()−FechaInicio via idTM=TA.idTM. SQL Server forbids outer refs mixed with other columns inside aggregates — compute per-row seconds in an inner derived table, then SUM.

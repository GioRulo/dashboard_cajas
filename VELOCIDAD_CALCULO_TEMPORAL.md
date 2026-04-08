# Análisis: Cálculo de Velocidad Promedio de Corrida

> **Este documento es temporal — borrarlo cuando ya no sea necesario.**

---

## 1. La fórmula actual (en `app.py`, línea ~1148)

```python
seg_corrida = max(0.0, (now - corrida_inicio_dt).total_seconds())
velocidad_promedio_corrida = round((corrida_fab * 3600.0) / seg_corrida, 0)
```

**Variables:**
| Variable | Origen SQL | Descripción |
|---|---|---|
| `corrida_fab` | `HC.cantidadFabricado` (HistorialCorridas) | Cantidad producida en la corrida activa |
| `corrida_inicio_dt` | `HC.fechaInicio` (HistorialCorridas) | Fecha/hora de inicio de la corrida activa |
| `now` | `datetime.now()` en Python | Hora actual del servidor |

**Lo que hace:**  
`velocidad = piezas_fabricadas × 3600 / segundos_transcurridos`  
= piezas por hora promedio desde que empezó la corrida.

---

## 2. El ejemplo que describes

- Corrida inició: ~8:00 AM (hora local México)
- Hora de observación: ~9:00 AM (hora local México)
- Tiempo transcurrido real: **1 hora = 3,600 segundos**
- Velocidad mostrada: **~1,300**

### ¿Qué debería dar si todo estuviera bien?

Si `corrida_fab` = 11,320 piezas → velocidad = 11,320 × 3600 / 3600 = **11,320 piezas/hora**  
Si `corrida_fab` = 1,301 piezas → velocidad = 1,301 × 3600 / 3600 = **1,301 ≈ 1,300 piezas/hora** ✓

---

## 3. Hipótesis del problema

### Hipótesis A — El "11,320" que ves NO es lo fabricado, sino el pedido (más probable)

En la pantalla de la máquina (`maquina.html`), el campo **"Piezas producidas"** se muestra como:

```
cantidad_fabricada / cantidad_pedido
```

Por ejemplo: **`1,301 / 11,320`**

Si el 11,320 que observaste es el número de la **derecha** (el pedido total), y las piezas fabricadas son **1,301**, entonces:

- Velocidad = 1,301 / 3,600s × 3,600 = **1,301 piezas/hora** → eso es lo que muestra el dashboard ✓

**La velocidad sería correcta**, pero quizás baja para esa máquina.

---

### Hipótesis B — `cantidadFabricado` almacena GOLPES, no piezas

Si la base de datos guarda golpes (strokes de la máquina) y no piezas reales, y el campo `pzaGolpe` (piezas por golpe) ≈ 8.7, entonces:

- `corrida_fab` = 1,301 golpes (lo que está en BD)
- Piezas reales = 1,301 × 8.7 ≈ 11,320 piezas ✓ (lo que el operador ve en el contador físico)
- Velocidad calculada = 1,301 × 3600 / 3600 = **1,301 golpes/hora** (en lugar de piezas/hora)

**La corrección sería:**

```python
corrida_piezas = corrida_fab * pzaGolpe
velocidad_promedio_corrida = round((corrida_piezas * 3600.0) / seg_corrida, 0)
```

Y también cambiar la cantidad mostrada:
```python
"cantidad": f"{int(corrida_fab * pzaGolpe):,}"
```

---

### Hipótesis C — Problema de zona horaria (timezone)

El **servidor Replit corre en UTC** (`datetime.now()` devuelve hora UTC, confirmado).

Si el **SQL Server de Azure guarda `fechaInicio` en hora local de México** (CDT = UTC-5 en abril):

| | Hora UTC | Hora México (CDT) |
|---|---|---|
| `corridaInicioActual` del SQL | 08:00 (interpretada como UTC, pero es local) | 08:00 AM local |
| `datetime.now()` en Replit | 14:00 UTC (cuando son las 9 AM México) | — |
| `seg_corrida` calculado | **14:00 - 08:00 = 6 horas = 21,600s** ❌ | debería ser 3,600s |

Con 21,600s: velocidad = 11,320 / 21,600 × 3,600 = **1,887 piezas/hora**

Con 25,200s (UTC-7): velocidad = 11,320 / 25,200 × 3,600 = **1,617 piezas/hora**

Ninguno da exactamente 1,300. **Esta hipótesis sola no explica el número.**

---

## 4. Cómo verificar cuál es el problema real

### Para confirmar Hipótesis A o B

Abre la pantalla de una máquina y mira el campo **"Piezas producidas"**:

- Si muestra algo como `1,301 / 11,320` → el número de la izquierda es `corrida_fab`
- Velocidad 1,300 ≈ 1,301 → **la velocidad es correcta en términos de la BD**, pero la duda es si la BD almacena golpes o piezas

**Para saber si es golpes o piezas:** compara `corrida_fab` con el contador físico de la máquina (el que ve el operador en el panel). Si el contador físico marca ~11,320 y el dashboard dice 1,301, entonces es golpes.

### Para confirmar Hipótesis C (timezone)

Ejecuta en el SQL Server:

```sql
SELECT GETDATE() AS hora_servidor, SYSUTCDATETIME() AS hora_utc
```

Si ambas son iguales → SQL Server está en UTC.  
Si difieren por 5-6 horas → SQL Server está en hora local México.

---

## 5. La corrección recomendada (según hipótesis)

### Si es Hipótesis A → No hay bug, solo la UI puede aclararse

La velocidad es correcta. El "11,320" es el pedido, no lo fabricado.

### Si es Hipótesis B → Aplicar `pzaGolpe` en la velocidad y en cantidad

```python
# Antes
corrida_fab = float(snap_row.get("corridaFabricado") or 0)
velocidad_promedio_corrida = round((corrida_fab * 3600.0) / seg_corrida, 0)

# Después
corrida_fab_golpes = float(snap_row.get("corridaFabricado") or 0)
corrida_fab = corrida_fab_golpes * pzaGolpe   # convertir a piezas
velocidad_promedio_corrida = round((corrida_fab * 3600.0) / seg_corrida, 0)
```

### Si es Hipótesis C → Usar `datetime.utcnow()` y almacenar `fechaInicio` en UTC

O alternativamente, usar `GETUTCDATE()` en el SQL en lugar de `GETDATE()`.

---

## 6. Campos relevantes en el dict de respuesta

| Campo UI | Variable Python | Origen |
|---|---|---|
| Velocidad promedio | `velocidadPromedioCorrida` | `corrida_fab * 3600 / seg_corrida` |
| Piezas producidas (corrida) | `cantidad` | `int(corrida_fab)` |
| Inicio corrida | `horaInicio` | `MIN(HC.fechaInicio)` del turno (no de la corrida) |
| `corridaInicioActual` | — | `HC.fechaInicio` de la corrida activa (TOP 1) |
| Piezas por golpe | `pzaGolpe` | `pzaGolpeProm` (promedio ponderado del turno) |

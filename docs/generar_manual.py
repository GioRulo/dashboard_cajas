from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.lib import colors
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table,
                                TableStyle, PageBreak, Image)
from PIL import Image as PILImage

def img(path, max_w_cm=16.0):
    w, h = PILImage.open(path).size
    max_w = max_w_cm * cm
    scale = min(1.0, max_w / w)
    pic = Image(path, width=w * scale, height=h * scale)
    pic.hAlign = "LEFT"
    return pic

DOC = "docs/Manual_Operadores_Tablero.pdf"

styles = getSampleStyleSheet()
H1 = ParagraphStyle("H1", parent=styles["Heading1"], fontSize=17, spaceAfter=8,
                    textColor=colors.HexColor("#123a5c"))
H2 = ParagraphStyle("H2", parent=styles["Heading2"], fontSize=13, spaceBefore=12,
                    spaceAfter=4, textColor=colors.HexColor("#1a5276"))
H3 = ParagraphStyle("H3", parent=styles["Heading3"], fontSize=11, spaceBefore=8,
                    spaceAfter=2, textColor=colors.HexColor("#21618c"))
P = ParagraphStyle("P", parent=styles["BodyText"], fontSize=9.5, leading=13,
                   spaceAfter=4)
B = ParagraphStyle("B", parent=P, leftIndent=14, bulletIndent=6)

def tabla(data, widths):
    t = Table(data, colWidths=widths)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1a5276")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9db8c8")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.white, colors.HexColor("#eef4f8")]),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return t

def pcell(txt, bold=False):
    st = ParagraphStyle("cell", parent=P, fontSize=8.5, leading=11, spaceAfter=0)
    if bold:
        txt = f"<b>{txt}</b>"
    return Paragraph(txt, st)

el = []

# ---------- Portada / intro ----------
el.append(Paragraph("Manual del Operador — Tablero de Monitoreo de Producción", H1))
el.append(Paragraph(
    "Este manual explica cada indicador de la pantalla de monitoreo (Monitor de máquina). "
    "El tablero se actualiza automáticamente cada 4 segundos y muestra la información del "
    "turno y la corrida activa de la máquina seleccionada (Miniline, Midline, DRO o Trasline).", P))
el.append(Paragraph(
    "Los datos provienen del sistema de planta: la máquina reporta su velocidad "
    "aproximadamente cada 15 segundos, por lo que un cambio real puede tardar hasta "
    "20 segundos en verse reflejado en pantalla.", P))

# ---------- 1. Encabezado ----------
el.append(Paragraph("1. Franja superior (encabezado)", H2))

el.append(Paragraph("1.1 ESTADO ACTUAL", H3))
el.append(img("docs/img/estado.png", 4.5))
el.append(Paragraph(
    "Muestra si la máquina está <b>Corriendo</b> o el nombre del paro activo "
    "(por ejemplo: Comida, Cambio, Ajuste, Falla mecánica…). Debajo aparece desde "
    "cuándo está en ese estado. Si no hay trabajo cargado, se indica "
    "<b>SIN TRABAJO CARGADO</b>.", P))

el.append(Paragraph("1.2 PARTE y ORDEN", H3))
el.append(img("docs/img/parte_orden.png", 5.5))
el.append(Paragraph(
    "Identifican el número de parte que se está fabricando y la orden (trabajo) en curso.", P))

el.append(Paragraph("1.3 PROGRESO", H3))
el.append(img("docs/img/progreso.png", 4.5))
el.append(Paragraph(
    "Piezas fabricadas de la corrida actual contra la cantidad pedida de la orden, "
    "con barra y porcentaje de avance.", P))

el.append(Paragraph("1.4 TIEMPO RESTANTE", H3))
el.append(img("docs/img/restante.png", 3.6))
el.append(Paragraph(
    "Estimación del tiempo para completar la orden: piezas que faltan divididas entre la "
    "velocidad promedio de la corrida. Si la velocidad cambia, la estimación se ajusta sola. "
    "Es una referencia, no una promesa: paros o cambios de ritmo la modifican.", P))

el.append(Paragraph("1.5 VELOCIDAD REAL", H3))
el.append(img("docs/img/velreal.png", 3.2))
el.append(Paragraph(
    "Última velocidad reportada por la propia máquina, convertida a <b>piezas por hora</b> "
    "(golpes por hora × piezas por golpe de la corrida). Es la lectura instantánea: sube y "
    "baja con el ritmo real de la máquina.", P))

el.append(Paragraph("1.6 ESTABILIDAD MÁQUINA (0 a 100)", H3))
el.append(img("docs/img/estab.png", 4.2))
el.append(Paragraph(
    "Califica qué tan estable ha corrido la máquina en los <b>últimos 10 minutos</b>. "
    "Se calcula con 4 componentes:", P))
el.append(tabla(
    [[pcell("Componente", True), pcell("Peso", True), pcell("Cómo califica", True)],
     [pcell("Tiempo entre paros"), pcell("45%"),
      pcell("0 paros = 100 puntos; cada paro resta 20 (5 o más paros = 0).")],
     [pcell("Minutos perdidos"), pcell("25%"),
      pcell("0 min perdidos = 100; 10 min perdidos = 0.")],
     [pcell("Microparos"), pcell("20%"),
      pcell("0 microparos = 100; cada uno resta 12.5 (8 o más = 0).")],
     [pcell("Variación de velocidad"), pcell("10%"),
      pcell("Penaliza solo las CAÍDAS de velocidad entre lecturas. Subir la velocidad "
            "no penaliza, pero justo después del cambio puede bajar unos minutos "
            "mientras la máquina se asienta; se recupera solo.")]],
    [4.2 * cm, 1.5 * cm, 10.3 * cm]))
el.append(Spacer(1, 4))
el.append(Paragraph(
    "<b>Colores:</b> Verde = 97 o más · Amarillo = 90 a 96.9 · Rojo = menos de 90. "
    "La flecha indica la tendencia: ▲ mejorando, ▼ empeorando, → estable.", P))

el.append(PageBreak())

# ---------- 2. KPIs ----------
el.append(Paragraph("2. Indicadores OEE (fila de tarjetas)", H2))
el.append(img("docs/img/kpis.png", 16.0))
el.append(Spacer(1, 4))
el.append(Paragraph(
    "El OEE mide el aprovechamiento global de la máquina en el turno. Es la multiplicación "
    "de tres factores: <b>OEE = Disponibilidad × Eficiencia × Calidad</b>.", P))

el.append(Paragraph("2.1 Disponibilidad (Disp.)", H3))
el.append(Paragraph(
    "Tiempo produciendo ÷ tiempo total del turno (producción + tiempo muerto). "
    "El tiempo de comida (hasta 30 min) NO cuenta como tiempo muerto, y los cambios/ajustes "
    "bonificados (autorizados) se consideran tiempo productivo para no castigar a la máquina.", P))

el.append(Paragraph("2.2 Eficiencia", H3))
el.append(Paragraph(
    "Qué tanto se aprovechó la velocidad máxima de la máquina mientras estuvo produciendo: "
    "(tiempo ideal por pieza × piezas fabricadas) ÷ tiempo productivo real. El tiempo ideal "
    "por pieza sale de la velocidad máxima configurada (golpes/hora × piezas por golpe). "
    "Si sale baja: la máquina corrió más lenta de lo que puede, o hubo microparos.", P))

el.append(Paragraph("2.3 Calidad", H3))
el.append(Paragraph(
    "(Piezas fabricadas − merma) ÷ piezas fabricadas. Refleja cuántas piezas salieron buenas.", P))

# ---------- 3. Paneles fila 1 ----------
el.append(Paragraph("3. Paneles de avance y velocidad", H2))

el.append(Paragraph("3.1 AVANCE", H3))
el.append(img("docs/img/avance.png", 9.5))
el.append(Paragraph(
    "Compara las piezas fabricadas del turno (ACTUAL) contra la META del turno "
    "(piezas por minuto planeadas × duración del turno). DIFERENCIA muestra cuántas piezas "
    "van arriba o abajo del plan al momento. La gráfica dibuja las dos líneas: "
    "la sólida es lo real y la punteada lo planeado.", P))

el.append(Paragraph("3.2 VELOCIDAD", H3))
el.append(img("docs/img/velocidad.png", 9.5))
el.append(Paragraph(
    "PROMEDIO: velocidad promedio de la corrida actual (piezas fabricadas ÷ tiempo "
    "transcurrido de la corrida, descontando la comida). A diferencia de VELOCIDAD REAL "
    "(instantánea), este promedio incluye toda la corrida, por eso cambia lento. "
    "META: velocidad objetivo para esta parte, obtenida del historial de las mejores "
    "corridas de la misma parte (percentil 75 de las 20 mejores). "
    "CUMPLIMIENTO: promedio ÷ meta, en porcentaje.", P))

el.append(Paragraph("3.3 FRECUENCIA PAROS", H3))
el.append(img("docs/img/paros.png", 9.5))
el.append(Paragraph(
    "Indica cada cuántos minutos ocurre un paro de producción, calculado <b>solo sobre el "
    "tiempo productivo</b> (se descuenta comida, cambio y ajuste, y el propio tiempo de los "
    "paros). ACTUAL es la corrida en curso; COMPARATIVO es la corrida de referencia "
    "(benchmark) de la misma parte. Mientras MÁS minutos entre paros, mejor.", P))

# ---------- 4. Paneles fila 2 ----------
el.append(Paragraph("4. Paneles de pérdidas", H2))

el.append(Paragraph("4.1 TIEMPO PERDIDO HOY", H3))
el.append(img("docs/img/perdido.png", 9.5))
el.append(Paragraph(
    "Desglose del tiempo muerto del día por tipo de paro (falla, ajuste, espera de "
    "material, etc.), ordenado del que más tiempo quitó al que menos. Sirve para atacar "
    "primero la causa que más está costando. Si dice “Sin datos”, no se han registrado paros.", P))

el.append(Paragraph("4.2 MICROPAROS", H3))
el.append(img("docs/img/microparos.png", 9.5))
el.append(Paragraph(
    "Un microparo es un paro de producción de <b>menos de 5 minutos</b>. "
    "HOY: microparos de la corrida actual. COMPARATIVO: los que tuvo la corrida de "
    "referencia (la mejor de las últimas 10 de esa parte). El semáforo compara ambos:", P))
el.append(tabla(
    [[pcell("Color", True), pcell("Significado", True)],
     [pcell("Verde"), pcell("Vas 30% o más abajo que la referencia (muy bien).")],
     [pcell("Amarillo"), pcell("Vas igual o algo abajo de la referencia.")],
     [pcell("Rojo"), pcell("Ya superaste los microparos de la referencia.")]],
    [2.5 * cm, 13.5 * cm]))

el.append(Paragraph("4.3 CAMBIO Y AJUSTE", H3))
el.append(img("docs/img/cambio.png", 9.5))
el.append(Paragraph(
    "Minutos usados en cambio de trabajo y ajuste en la corrida actual (ACTUAL) contra el "
    "tiempo de referencia histórico de esa parte (COMPARATIVO, percentil 75 de las mejores "
    "corridas). El semáforo indica si el cambio se hizo en tiempo o se excedió.", P))

# ---------- 5. Ticker ----------
el.append(Paragraph("5. Franja IA + ALERTAS", H2))
el.append(img("docs/img/ticker.png", 16.0))
el.append(Spacer(1, 4))
el.append(Paragraph(
    "Mensaje generado por el supervisor de inteligencia artificial (cuando está activado en "
    "Configuración). Analiza los datos recientes y sugiere una acción de velocidad: "
    "<b>SUBIR</b>, <b>BAJAR</b> o <b>MANTENER</b> — nunca da una cifra exacta de velocidad; "
    "la decisión final es del operador. También compara el promedio actual contra la meta y "
    "los paros actuales contra los de la corrida anterior.", P))

# ---------- 6. Guía rápida ----------
el.append(Paragraph("6. Guía rápida para el operador", H2))
el.append(tabla(
    [[pcell("Si ves esto…", True), pcell("Qué significa / qué hacer", True)],
     [pcell("OEE bajo pero Calidad alta"),
      pcell("El problema es tiempo muerto o velocidad. Revisa TIEMPO PERDIDO HOY y Eficiencia.")],
     [pcell("Eficiencia baja sin paros visibles"),
      pcell("La máquina corre lenta o hay microparos. Revisa el panel MICROPAROS.")],
     [pcell("Estabilidad baja justo tras subir velocidad"),
      pcell("Normal: la variación de velocidad penaliza unos minutos. Si la máquina se "
            "mantiene, se recupera sola en ~10 minutos.")],
     [pcell("DIFERENCIA negativa en AVANCE"),
      pcell("Vas abajo del plan del turno. Revisa velocidad y paros recientes.")],
     [pcell("CUMPLIMIENTO de velocidad < 100%"),
      pcell("El promedio de la corrida va abajo de la meta histórica de esa parte.")],
     [pcell("Semáforo rojo en MICROPAROS"),
      pcell("Ya hay más microparos que en la corrida de referencia: buscar causa "
            "(alimentación, material, sensores).")],
     [pcell("CAMBIO Y AJUSTE en rojo"),
      pcell("El cambio tomó más tiempo que la referencia histórica de la parte.")]],
    [5.5 * cm, 10.5 * cm]))
el.append(Spacer(1, 10))
el.append(Paragraph(
    "Notas: la pantalla se actualiza cada 4 segundos; la comida se descuenta (máx. 30 min) "
    "de todos los cálculos para no castigar a la máquina; las metas y comparativos salen del "
    "historial real de cada parte, no de valores fijos.", P))

SimpleDocTemplate(DOC, pagesize=letter,
                  leftMargin=2 * cm, rightMargin=2 * cm,
                  topMargin=1.8 * cm, bottomMargin=1.8 * cm,
                  title="Manual del Operador — Tablero de Producción").build(el)
print("OK", DOC)

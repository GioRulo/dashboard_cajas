import { useEffect, useState } from "react";

const COLORS = {
  bg: "#0A0A0F",
  panel: "#0E0E18",
  panelBorder: "#1E1E30",
  gold: "#C9A227",
  goldLight: "#E8C44A",
  red: "#FF3B30",
  orange: "#FF9F0A",
  green: "#00E05A",
  text: "#FFFFFF",
  textMuted: "#8888AA",
  textDim: "#55557A",
};

const MOCK_DATA = {
  nombre: "Línea de Ensamble 7",
  estado: "Corriendo",
  tiempoCorrida: { h: 3, m: 42, s: 17 },
  oee: 87,
  disponibilidad: 94,
  rendimiento: 91,
  calidad: 99,
  trendOEE: "up" as const,
  trendDisp: "up" as const,
  trendEfic: "down" as const,
  trendCalidad: "neutral" as const,
  velocidadPromedioCorrida: 112,
  velocidadObjetivo: 120,
  cumplimientoVelocidad: 93.3,
  cantidad: 3840,
  cantidadPedido: 4800,
  partActual: "0472-BRKT-SS",
  microparosActual: 14,
  microparosBenchmark: 10,
  tiempoMicroparosActual: "00:42:10",
  tiempoMicroparosBenchmark: "00:30:00",
  parosPorHoraActual: 2.33,
  parosPorHoraBenchmark: 1.5,
};

function getKpiColor(value: number) {
  if (value < 70) return COLORS.red;
  if (value <= 85) return COLORS.orange;
  return COLORS.green;
}

function CircularGauge({
  value,
  label,
  trend,
  size = 150,
}: {
  value: number;
  label: string;
  trend: "up" | "down" | "neutral";
  size?: number;
}) {
  const color = getKpiColor(value);
  const cx = 68;
  const cy = 68;
  const radius = 52;

  const toRad = (deg: number) => (deg * Math.PI) / 180;

  function arcPath(startDeg: number, endDeg: number, r: number) {
    const s = toRad(startDeg);
    const e = toRad(endDeg);
    const x1 = cx + r * Math.cos(s);
    const y1 = cy + r * Math.sin(s);
    const x2 = cx + r * Math.cos(e);
    const y2 = cy + r * Math.sin(e);
    const large = endDeg - startDeg > 180 ? 1 : 0;
    return `M ${x1} ${y1} A ${r} ${r} 0 ${large} 1 ${x2} ${y2}`;
  }

  const trackPath = arcPath(-225, 45, radius);
  const valueFraction = Math.min(value / 100, 1);
  const valueEndDeg = -225 + valueFraction * 270;
  const valuePath = valueFraction > 0 ? arcPath(-225, valueEndDeg, radius) : "";

  const indicatorAngle = toRad(-225 + valueFraction * 270);
  const indicatorX = cx + (radius + 8) * Math.cos(indicatorAngle);
  const indicatorY = cy + (radius + 8) * Math.sin(indicatorAngle);

  const trendSymbol = trend === "up" ? "▲" : trend === "down" ? "▼" : "→";
  const trendColor = trend === "up" ? COLORS.green : trend === "down" ? COLORS.red : COLORS.textMuted;

  return (
    <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 4 }}>
      <svg width={size} height={size} viewBox="0 0 136 136">
        <defs>
          <filter id={`glow-${label}`} x="-30%" y="-30%" width="160%" height="160%">
            <feGaussianBlur stdDeviation="4" result="blur" />
            <feMerge>
              <feMergeNode in="blur" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
        </defs>
        <path d={trackPath} fill="none" stroke="#1E1E30" strokeWidth="10" strokeLinecap="round" />
        {valuePath && (
          <path
            d={valuePath}
            fill="none"
            stroke={color}
            strokeWidth="10"
            strokeLinecap="round"
            filter={`url(#glow-${label})`}
            style={{ transition: "all 0.8s ease" }}
          />
        )}
        {valueFraction > 0.01 && (
          <circle cx={indicatorX} cy={indicatorY} r="4" fill={color} filter={`url(#glow-${label})`} />
        )}
        <text x={cx} y={cy - 6} textAnchor="middle" fill={color} fontSize="26" fontWeight="800" fontFamily="monospace">
          {value}%
        </text>
        <text x={cx} y={cy + 14} textAnchor="middle" fill={COLORS.textMuted} fontSize="10" fontFamily="sans-serif">
          {label}
        </text>
        <text x={cx + 24} y={cy + 30} textAnchor="middle" fill={trendColor} fontSize="14" fontWeight="700">
          {trendSymbol}
        </text>
      </svg>
    </div>
  );
}

function Speedometer({
  actual,
  target,
  size = 180,
}: {
  actual: number;
  target: number;
  size?: number;
}) {
  const cx = 90;
  const cy = 90;
  const radius = 72;
  const maxVal = target * 1.2;
  const fraction = Math.min(actual / maxVal, 1);
  const needleAngle = -180 + fraction * 180;
  const needleRad = (needleAngle * Math.PI) / 180;
  const needleLen = 60;
  const nx = cx + needleLen * Math.cos(needleRad);
  const ny = cy + needleLen * Math.sin(needleRad);

  const cumplimiento = actual / target;
  const color = cumplimiento < 0.85 ? COLORS.red : cumplimiento < 0.95 ? COLORS.orange : COLORS.green;

  function semiArcPath(startDeg: number, endDeg: number, r: number) {
    const s = (startDeg * Math.PI) / 180;
    const e = (endDeg * Math.PI) / 180;
    const x1 = cx + r * Math.cos(s);
    const y1 = cy + r * Math.sin(s);
    const x2 = cx + r * Math.cos(e);
    const y2 = cy + r * Math.sin(e);
    const large = endDeg - startDeg > 180 ? 1 : 0;
    return `M ${x1} ${y1} A ${r} ${r} 0 ${large} 1 ${x2} ${y2}`;
  }

  const redEnd = -180 + 0.7 * 180;
  const orangeEnd = -180 + 0.9 * 180;

  return (
    <div style={{ display: "flex", flexDirection: "column", alignItems: "center" }}>
      <svg width={size} height={size * 0.65} viewBox="0 0 180 117">
        <defs>
          <filter id="needle-glow" x="-50%" y="-50%" width="200%" height="200%">
            <feGaussianBlur stdDeviation="3" result="blur" />
            <feMerge><feMergeNode in="blur" /><feMergeNode in="SourceGraphic" /></feMerge>
          </filter>
        </defs>
        <path d={semiArcPath(-180, 0, radius)} fill="none" stroke="#1A1A2A" strokeWidth="14" strokeLinecap="round" />
        <path d={semiArcPath(-180, redEnd, radius)} fill="none" stroke={COLORS.red} strokeWidth="14" strokeOpacity="0.6" />
        <path d={semiArcPath(redEnd, orangeEnd, radius)} fill="none" stroke={COLORS.orange} strokeWidth="14" strokeOpacity="0.6" />
        <path d={semiArcPath(orangeEnd, 0, radius)} fill="none" stroke={COLORS.green} strokeWidth="14" strokeOpacity="0.6" />

        <line
          x1={cx} y1={cy}
          x2={nx} y2={ny}
          stroke={color}
          strokeWidth="3"
          strokeLinecap="round"
          filter="url(#needle-glow)"
          style={{ transition: "all 1s ease" }}
        />
        <circle cx={cx} cy={cy} r="7" fill={color} filter="url(#needle-glow)" />
        <circle cx={cx} cy={cy} r="3" fill={COLORS.bg} />

        <text x={cx} y={cy - 18} textAnchor="middle" fill={color} fontSize="20" fontWeight="900" fontFamily="monospace">
          {actual}
        </text>
        <text x={cx} y={cy - 4} textAnchor="middle" fill={COLORS.textMuted} fontSize="9" fontFamily="sans-serif">
          ppm actual
        </text>

        <text x={18} y={108} textAnchor="middle" fill={COLORS.red} fontSize="9" fontFamily="monospace">0</text>
        <text x={cx} y={30} textAnchor="middle" fill={COLORS.gold} fontSize="9" fontFamily="monospace">{Math.round(maxVal * 0.5)}</text>
        <text x={162} y={108} textAnchor="middle" fill={COLORS.green} fontSize="9" fontFamily="monospace">{Math.round(maxVal)}</text>

        <text x={cx} y={108} textAnchor="middle" fill={COLORS.gold} fontSize="10" fontFamily="sans-serif">
          Meta: {target} ppm
        </text>
      </svg>
    </div>
  );
}

function ElapsedTimer({ h, m, s }: { h: number; m: number; s: number }) {
  const [time, setTime] = useState({ h, m, s });
  useEffect(() => {
    const interval = setInterval(() => {
      setTime((prev) => {
        let { h, m, s } = prev;
        s++;
        if (s >= 60) { s = 0; m++; }
        if (m >= 60) { m = 0; h++; }
        return { h, m, s };
      });
    }, 1000);
    return () => clearInterval(interval);
  }, []);
  const fmt = (n: number) => String(n).padStart(2, "0");
  return (
    <span style={{ fontFamily: "monospace", fontSize: "1.15rem", color: COLORS.textMuted, letterSpacing: "0.05em" }}>
      {fmt(time.h)}:{fmt(time.m)}:{fmt(time.s)}
    </span>
  );
}

function HeroSection() {
  const isRunning = MOCK_DATA.estado === "Corriendo";
  return (
    <div style={{
      display: "flex",
      alignItems: "center",
      justifyContent: "space-between",
      padding: "18px 28px",
      background: `linear-gradient(135deg, #0E0E18 0%, #12121F 100%)`,
      borderBottom: `1px solid ${COLORS.panelBorder}`,
      borderRadius: "12px 12px 0 0",
    }}>
      <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
        <span style={{ fontSize: "0.7rem", color: COLORS.gold, fontWeight: 700, letterSpacing: "0.18em", textTransform: "uppercase" }}>
          Estación de Producción
        </span>
        <span style={{ fontSize: "1.65rem", fontWeight: 900, color: COLORS.text, letterSpacing: "-0.01em" }}>
          {MOCK_DATA.nombre}
        </span>
        <span style={{ fontSize: "0.8rem", color: COLORS.textMuted, fontFamily: "monospace" }}>
          Parte: <span style={{ color: COLORS.goldLight }}>{MOCK_DATA.partActual}</span>
        </span>
      </div>

      <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 8 }}>
        <div style={{
          padding: "10px 28px",
          borderRadius: 8,
          fontWeight: 900,
          fontSize: "1.3rem",
          letterSpacing: "0.12em",
          color: isRunning ? COLORS.green : COLORS.red,
          border: `2px solid ${isRunning ? COLORS.green : COLORS.red}`,
          background: isRunning ? "rgba(0,224,90,0.08)" : "rgba(255,59,48,0.1)",
          boxShadow: isRunning
            ? `0 0 18px rgba(0,224,90,0.35), inset 0 0 12px rgba(0,224,90,0.08)`
            : `0 0 18px rgba(255,59,48,0.35), inset 0 0 12px rgba(255,59,48,0.08)`,
          animation: isRunning ? "glow-pulse 2s ease-in-out infinite" : "glow-pulse-red 2s ease-in-out infinite",
        }}>
          {isRunning ? "● CORRIENDO" : "■ PARADA"}
        </div>
        <ElapsedTimer h={MOCK_DATA.tiempoCorrida.h} m={MOCK_DATA.tiempoCorrida.m} s={MOCK_DATA.tiempoCorrida.s} />
      </div>

      <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", gap: 4 }}>
        <span style={{ fontSize: "0.7rem", color: COLORS.textDim, letterSpacing: "0.08em" }}>TURNO ACTUAL</span>
        <span style={{ fontFamily: "monospace", fontSize: "1.5rem", color: COLORS.gold, fontWeight: 700 }}>
          {new Date().toLocaleTimeString("es-MX", { hour: "2-digit", minute: "2-digit" })}
        </span>
        <span style={{ fontSize: "0.7rem", color: COLORS.textDim }}>
          {new Date().toLocaleDateString("es-MX", { weekday: "short", day: "2-digit", month: "short" })}
        </span>
      </div>
    </div>
  );
}

function GaugeRow() {
  return (
    <div style={{
      display: "grid",
      gridTemplateColumns: "repeat(4, 1fr)",
      gap: 0,
      background: COLORS.panel,
      borderBottom: `1px solid ${COLORS.panelBorder}`,
      padding: "16px 8px",
    }}>
      {[
        { value: MOCK_DATA.oee, label: "OEE", trend: MOCK_DATA.trendOEE },
        { value: MOCK_DATA.disponibilidad, label: "Disponibilidad", trend: MOCK_DATA.trendDisp },
        { value: MOCK_DATA.rendimiento, label: "Eficiencia", trend: MOCK_DATA.trendEfic },
        { value: MOCK_DATA.calidad, label: "Calidad", trend: MOCK_DATA.trendCalidad },
      ].map((kpi, i) => (
        <div key={i} style={{
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          padding: "4px 12px",
          borderRight: i < 3 ? `1px solid ${COLORS.panelBorder}` : "none",
        }}>
          <CircularGauge value={kpi.value} label={kpi.label} trend={kpi.trend} size={148} />
        </div>
      ))}
    </div>
  );
}

function SpeedometerPanel() {
  const pct = MOCK_DATA.cumplimientoVelocidad;
  const color = pct < 85 ? COLORS.red : pct < 95 ? COLORS.orange : COLORS.green;
  return (
    <div style={{
      background: COLORS.panel,
      borderRadius: 10,
      border: `1.5px solid ${color}`,
      boxShadow: `0 0 18px ${color}22`,
      padding: "14px 12px",
      display: "flex",
      flexDirection: "column",
      alignItems: "center",
      gap: 6,
    }}>
      <span style={{ color: COLORS.gold, fontWeight: 700, fontSize: "0.7rem", letterSpacing: "0.15em" }}>
        CUMPLIMIENTO VELOCIDAD
      </span>
      <Speedometer actual={MOCK_DATA.velocidadPromedioCorrida} target={MOCK_DATA.velocidadObjetivo} size={180} />
      <div style={{
        fontSize: "1.8rem",
        fontWeight: 900,
        color,
        fontFamily: "monospace",
        letterSpacing: "-0.02em",
      }}>
        {pct.toFixed(1)}%
      </div>
      <div style={{ display: "flex", gap: 16, fontSize: "0.78rem" }}>
        <span style={{ color: COLORS.textMuted }}>Prom: <span style={{ color, fontWeight: 700 }}>{MOCK_DATA.velocidadPromedioCorrida}</span></span>
        <span style={{ color: COLORS.textMuted }}>Meta: <span style={{ color: COLORS.gold, fontWeight: 700 }}>{MOCK_DATA.velocidadObjetivo}</span></span>
      </div>
    </div>
  );
}

function ProductionPanel() {
  const pct = Math.min(MOCK_DATA.cantidad / MOCK_DATA.cantidadPedido, 1);
  const color = pct < 0.7 ? COLORS.red : pct < 0.85 ? COLORS.orange : COLORS.green;
  const circumference = 2 * Math.PI * 42;
  const filledLen = pct * circumference;

  return (
    <div style={{
      background: COLORS.panel,
      borderRadius: 10,
      border: `1.5px solid ${COLORS.panelBorder}`,
      padding: "14px 16px",
      display: "flex",
      flexDirection: "column",
      alignItems: "center",
      gap: 10,
    }}>
      <span style={{ color: COLORS.gold, fontWeight: 700, fontSize: "0.7rem", letterSpacing: "0.15em" }}>
        PRODUCCIÓN
      </span>
      <div style={{ position: "relative", width: 110, height: 110 }}>
        <svg width="110" height="110" viewBox="0 0 110 110">
          <defs>
            <filter id="prod-glow" x="-30%" y="-30%" width="160%" height="160%">
              <feGaussianBlur stdDeviation="3" result="blur" />
              <feMerge><feMergeNode in="blur" /><feMergeNode in="SourceGraphic" /></feMerge>
            </filter>
          </defs>
          <circle cx="55" cy="55" r="42" fill="none" stroke="#1A1A2A" strokeWidth="10" />
          <circle
            cx="55" cy="55" r="42"
            fill="none"
            stroke={color}
            strokeWidth="10"
            strokeDasharray={`${filledLen} ${circumference}`}
            strokeLinecap="round"
            transform="rotate(-90 55 55)"
            filter="url(#prod-glow)"
            style={{ transition: "all 1s ease" }}
          />
          <text x="55" y="50" textAnchor="middle" fill={color} fontSize="16" fontWeight="900" fontFamily="monospace">
            {Math.round(pct * 100)}%
          </text>
          <text x="55" y="65" textAnchor="middle" fill={COLORS.textMuted} fontSize="9" fontFamily="sans-serif">
            turno
          </text>
        </svg>
      </div>
      <div style={{ textAlign: "center" }}>
        <div style={{ fontSize: "1.4rem", fontWeight: 900, fontFamily: "monospace", color }}>
          {MOCK_DATA.cantidad.toLocaleString()}
        </div>
        <div style={{ fontSize: "0.75rem", color: COLORS.textMuted }}>
          de <span style={{ color: COLORS.gold }}>{MOCK_DATA.cantidadPedido.toLocaleString()}</span> meta
        </div>
      </div>
    </div>
  );
}

function MicroparosPanel() {
  const actual = MOCK_DATA.microparosActual;
  const meta = MOCK_DATA.microparosBenchmark;
  const isOverMeta = actual > meta;
  const barPct = Math.min(actual / (meta * 2), 1);
  const metaPct = Math.min(meta / (meta * 2), 1);
  const color = isOverMeta ? COLORS.red : COLORS.green;
  return (
    <div style={{
      background: COLORS.panel,
      borderRadius: 10,
      border: `1.5px solid ${color}`,
      boxShadow: `0 0 14px ${color}22`,
      padding: "14px 16px",
      display: "flex",
      flexDirection: "column",
      gap: 10,
    }}>
      <span style={{ color: COLORS.gold, fontWeight: 700, fontSize: "0.7rem", letterSpacing: "0.15em" }}>
        MICROPAROS
      </span>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <div style={{ textAlign: "center" }}>
          <div style={{ fontSize: "2.2rem", fontWeight: 900, color, fontFamily: "monospace" }}>{actual}</div>
          <div style={{ fontSize: "0.7rem", color: COLORS.textMuted }}>Actual</div>
          <div style={{ fontSize: "0.75rem", color: COLORS.textMuted, fontFamily: "monospace" }}>{MOCK_DATA.tiempoMicroparosActual}</div>
        </div>
        <div style={{ color: COLORS.textDim, fontSize: "0.85rem", fontWeight: 700 }}>VS</div>
        <div style={{ textAlign: "center" }}>
          <div style={{ fontSize: "2.2rem", fontWeight: 900, color: COLORS.gold, fontFamily: "monospace" }}>{meta}</div>
          <div style={{ fontSize: "0.7rem", color: COLORS.textMuted }}>Meta</div>
          <div style={{ fontSize: "0.75rem", color: COLORS.textMuted, fontFamily: "monospace" }}>{MOCK_DATA.tiempoMicroparosBenchmark}</div>
        </div>
      </div>
      <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
        <div style={{ position: "relative", height: 8, background: "#1A1A2A", borderRadius: 4, overflow: "hidden" }}>
          <div style={{ position: "absolute", left: 0, top: 0, height: "100%", width: `${metaPct * 100}%`, background: COLORS.gold, opacity: 0.35, borderRadius: 4 }} />
          <div style={{ position: "absolute", left: 0, top: 0, height: "100%", width: `${barPct * 100}%`, background: color, borderRadius: 4, transition: "width 0.8s ease" }} />
        </div>
        <div style={{ fontSize: "0.75rem", color: color, fontWeight: 700, textAlign: "center" }}>
          {isOverMeta ? `▲ ${actual - meta} más que meta` : `▼ ${meta - actual} bajo la meta`}
        </div>
      </div>
    </div>
  );
}

function ParosHoraPanel() {
  const actual = MOCK_DATA.parosPorHoraActual;
  const meta = MOCK_DATA.parosPorHoraBenchmark;
  const isOver = actual > meta;
  const color = isOver ? COLORS.red : COLORS.green;
  return (
    <div style={{
      background: COLORS.panel,
      borderRadius: 10,
      border: `1.5px solid ${color}`,
      boxShadow: `0 0 14px ${color}22`,
      padding: "14px 16px",
      display: "flex",
      flexDirection: "column",
      alignItems: "center",
      gap: 8,
    }}>
      <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
        <span style={{ color: COLORS.gold, fontWeight: 700, fontSize: "0.7rem", letterSpacing: "0.15em" }}>
          PAROS / HORA
        </span>
        {isOver && (
          <span style={{ fontSize: "1rem", animation: "blink 1s ease-in-out infinite" }}>⚠</span>
        )}
      </div>
      <div style={{ fontSize: "3.2rem", fontWeight: 900, color, fontFamily: "monospace", letterSpacing: "-0.03em", lineHeight: 1 }}>
        {actual.toFixed(2)}
      </div>
      <div style={{ fontSize: "0.8rem", color: COLORS.textMuted }}>
        Meta: <span style={{ color: COLORS.gold, fontWeight: 700 }}>{meta.toFixed(2)}</span>
      </div>
      <div style={{
        padding: "4px 12px",
        borderRadius: 20,
        background: `${color}22`,
        color,
        fontSize: "0.72rem",
        fontWeight: 700,
        letterSpacing: "0.06em",
      }}>
        {isOver ? `+${(actual - meta).toFixed(2)} sobre meta` : `${(meta - actual).toFixed(2)} bajo meta`}
      </div>
    </div>
  );
}

export default function MachinaDashboard() {
  return (
    <>
      <style>{`
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700;900&display=swap');

        @keyframes glow-pulse {
          0%, 100% { box-shadow: 0 0 18px rgba(0,224,90,0.35), inset 0 0 12px rgba(0,224,90,0.08); }
          50% { box-shadow: 0 0 32px rgba(0,224,90,0.65), inset 0 0 20px rgba(0,224,90,0.15); }
        }
        @keyframes glow-pulse-red {
          0%, 100% { box-shadow: 0 0 18px rgba(255,59,48,0.35), inset 0 0 12px rgba(255,59,48,0.08); }
          50% { box-shadow: 0 0 32px rgba(255,59,48,0.65), inset 0 0 20px rgba(255,59,48,0.15); }
        }
        @keyframes blink {
          0%, 100% { opacity: 1; color: #FF9F0A; }
          50% { opacity: 0.4; color: #FF3B30; }
        }

        .mock-dashboard * {
          box-sizing: border-box;
          font-family: 'Inter', system-ui, sans-serif;
        }
        .mock-dashboard {
          background: #0A0A0F;
          min-height: 100vh;
          padding: 0;
          color: #FFFFFF;
        }
      `}</style>

      <div className="mock-dashboard">
        <div style={{
          maxWidth: 1280,
          margin: "0 auto",
          padding: "12px 16px",
          display: "flex",
          flexDirection: "column",
          gap: 12,
          minHeight: "100vh",
        }}>
          <div style={{
            background: COLORS.panel,
            borderRadius: 12,
            border: `1px solid ${COLORS.panelBorder}`,
            overflow: "hidden",
            boxShadow: "0 8px 32px rgba(0,0,0,0.5)",
          }}>
            <HeroSection />
            <GaugeRow />

            <div style={{
              display: "grid",
              gridTemplateColumns: "1fr 1fr 1fr 1fr",
              gap: 12,
              padding: "14px",
            }}>
              <SpeedometerPanel />
              <ProductionPanel />
              <MicroparosPanel />
              <ParosHoraPanel />
            </div>

            <div style={{
              padding: "10px 14px 14px",
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              borderTop: `1px solid ${COLORS.panelBorder}`,
            }}>
              <div style={{ fontSize: "0.7rem", color: COLORS.textDim, letterSpacing: "0.05em" }}>
                PROPUESTA VISUAL · DATOS SIMULADOS · {MOCK_DATA.nombre.toUpperCase()}
              </div>
              <div style={{ display: "flex", gap: 16, fontSize: "0.72rem", color: COLORS.textMuted }}>
                <span>● <span style={{ color: COLORS.green }}>Verde</span> &gt; 85%</span>
                <span>● <span style={{ color: COLORS.orange }}>Naranja</span> 70–85%</span>
                <span>● <span style={{ color: COLORS.red }}>Rojo</span> &lt; 70%</span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </>
  );
}

/** Small dependency-free SVG charts. They print cleanly and read their colours from CSS variables. */

const W = 300;
const H = 168;
const PAD = { top: 22, bottom: 30, side: 10 };

/**
 * Column chart. data: [{ label, value, active? }]. Columns that are not `active` are drawn lighter,
 * which is how the current shift stands out among earlier shifts.
 */
export function ColumnChart({ title, data, color = "var(--accent)", unit = "" }) {
  const n = data.length;
  const max = Math.max(...data.map((d) => d.value), 1);
  const plotH = H - PAD.top - PAD.bottom;
  const slot = (W - PAD.side * 2) / n;
  const bar = Math.min(48, slot * 0.62);
  const labelEvery = Math.ceil(n / 8);
  const summary = `${title}: ${data.map((d) => `${d.label} ${d.value}${unit}`).join(", ")}`;

  return (
    <figure className="chart">
      <figcaption>{title}</figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={summary}>
        <line x1={PAD.side} x2={W - PAD.side} y1={H - PAD.bottom} y2={H - PAD.bottom} className="chart-axis" />
        {data.map((d, i) => {
          const h = Math.max((d.value / max) * plotH, d.value > 0 ? 2 : 0);
          const x = PAD.side + slot * i + (slot - bar) / 2;
          const y = H - PAD.bottom - h;
          const active = d.active !== false;
          return (
            <g key={`${d.label}-${i}`}>
              <rect x={x} y={y} width={bar} height={h} rx="2" style={{ fill: color }} opacity={active ? 1 : 0.4} />
              {n <= 12 && (
                <text x={x + bar / 2} y={y - 5} textAnchor="middle" className="chart-value">
                  {d.value.toLocaleString()}
                </text>
              )}
              {i % labelEvery === 0 && (
                <text x={x + bar / 2} y={H - PAD.bottom + 15} textAnchor="middle" className="chart-label">
                  {d.label}
                </text>
              )}
            </g>
          );
        })}
      </svg>
    </figure>
  );
}

/** Horizontal bars for a short list, e.g. anomalies by type. data: [{ label, value }]. */
export function BarList({ title, data, color = "var(--accent)" }) {
  const max = Math.max(...data.map((d) => d.value), 1);
  return (
    <figure className="chart chart-bars">
      <figcaption>{title}</figcaption>
      <ul>
        {data.map((d) => (
          <li key={d.label}>
            <span className="chart-bar-label">{d.label}</span>
            <span className="chart-bar-track">
              <span className="chart-bar-fill" style={{ width: `${(d.value / max) * 100}%`, background: color }} />
            </span>
            <span className="chart-bar-value">{d.value.toLocaleString()}</span>
          </li>
        ))}
      </ul>
    </figure>
  );
}

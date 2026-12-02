import { Download, Printer } from "lucide-react";
import { BarList, ColumnChart } from "./charts.jsx";
import { Button, DataTable, Metric } from "./ui.jsx";

const STATUS_TONE = { "On target": "ok", "Needs attention": "warn", Critical: "danger" };
const RATING_TONE = { Strong: "ok", Acceptable: "warn", Weak: "danger" };
const PRIORITY_TONE = { High: "danger", Medium: "warn", Low: "neutral" };

const label = (s) => `${s.shift_date} ${s.shift_name}`;
// "2026-11-23 Shift B" -> "11-23 B"
const short = (s) => `${s.shift_date.slice(5)} ${s.shift_name.replace(/^shift\s*/i, "")}`;

const signed = (n) => `${n > 0 ? "+" : ""}${n.toLocaleString()}`;
const pct = (p) => (p === null || p === undefined ? "n/a" : `${p > 0 ? "+" : ""}${Number(p).toFixed(1)}%`);

function Tag({ tone = "neutral", children }) {
  return <span className={`tag tag-${tone}`}>{children}</span>;
}

function Change({ name, change, unit = "", higherIsBetter }) {
  const { current, previous, difference, percentage_change: p } = change;
  const good = difference === 0 ? null : higherIsBetter ? difference > 0 : difference < 0;
  return (
    <Metric
      label={name}
      value={`${current.toLocaleString()}${unit}`}
      tone={good === null ? undefined : good ? "ok" : "bad"}
      sub={`${signed(difference)}${unit} vs ${previous.toLocaleString()}${unit} (${pct(p)})`}
    />
  );
}

function Section({ n, title, children }) {
  return (
    <section className="report-sec">
      <h2><span className="report-num">{n}</span>{title}</h2>
      {children}
    </section>
  );
}

/**
 * The shift report, built from the agent's structured result. The sections, tables and charts
 * are the same for every report; only the numbers and the short texts change.
 */
export default function ShiftReportView({ result, onDownload }) {
  const { shifts, comparison: cmp, anomalies, narrative: nar } = result;
  const current = shifts[shifts.length - 1];
  const m = current.metrics;
  const multi = shifts.length > 1;
  const files = [...new Set(shifts.flatMap((s) => s.files))];
  const assess = Object.fromEntries(nar.line_assessments.map((a) => [a.line, a]));
  const lines = m.line_metrics;
  const order = { High: 0, Medium: 1, Low: 2 };
  const actions = [...nar.recommended_actions].sort((a, b) => order[a.priority] - order[b.priority]);
  const byShift = (pick) => shifts.map((s, i) => ({ label: short(s), value: pick(s.metrics), active: i === shifts.length - 1 }));
  const byLine = (pick) => lines.map((l) => ({ label: l.line, value: pick(l) }));
  const types = ["High Downtime", "High Defect Count", "Low Production"].map((t) => ({
    label: t, value: anomalies.filter((a) => a.type === t && a.shift === label(current)).length,
  }));

  return (
    <article className="report-doc" aria-label="Production shift report">
      <header className="report-head">
        <div>
          <h2 className="report-title">Production Shift Report</h2>
          <dl className="report-meta">
            <div><dt>Current shift</dt><dd>{label(current)}</dd></div>
            <div><dt>Compared with</dt><dd>{cmp ? cmp.previous_shift : "Not applicable (one shift)"}</dd></div>
            <div><dt>Shifts covered</dt><dd>{shifts.length}</dd></div>
            <div><dt>Files</dt><dd>{files.join(", ")}</dd></div>
          </dl>
        </div>
        <div className="report-head-side no-print">
          <span className={`status-pill status-pill-${STATUS_TONE[nar.status]}`}>{nar.status}</span>
          <div className="actions">
            <Button icon={Printer} onClick={() => window.print()}>Print or save as PDF</Button>
            <Button icon={Download} onClick={onDownload}>Download .md</Button>
          </div>
        </div>
      </header>

      <Section n={1} title="Executive summary">
        <p className="report-lead">{nar.executive_summary}</p>
        {nar.key_findings.length > 0 && (
          <ul className="report-findings">
            {nar.key_findings.map((f, i) => <li key={i}>{f}</li>)}
          </ul>
        )}
      </Section>

      <Section n={2} title="Production KPI summary">
        <div className="metrics report-metrics">
          {cmp ? (
            <>
              <Change name="Units produced" change={cmp.total_production} higherIsBetter />
              <Change name="Downtime" unit=" min" change={cmp.total_downtime} />
              <Change name="Defects" change={cmp.total_defects} />
            </>
          ) : (
            <>
              <Metric label="Units produced" value={m.total_production.toLocaleString()} />
              <Metric label="Downtime" value={`${m.total_downtime} min`} />
              <Metric label="Defects" value={m.total_defects} />
            </>
          )}
          <Metric label="Machines" value={m.machine_count} sub={`${m.line_count} production line${m.line_count === 1 ? "" : "s"}`} />
        </div>
      </Section>

      <Section n={3} title="Shift comparison and trend">
        {multi ? (
          <>
            <div className="charts">
              <ColumnChart title="Units produced" data={byShift((x) => x.total_production)} color="var(--accent)" />
              <ColumnChart title="Downtime (min)" data={byShift((x) => x.total_downtime)} color="var(--chart-warn)" />
              <ColumnChart title="Defects" data={byShift((x) => x.total_defects)} color="var(--chart-bad)" />
            </div>
            <DataTable
              columns={["Shift", "Units", "Downtime (min)", "Defects", "Machines", "Lines"]}
              rows={shifts.map((s) => [label(s), s.metrics.total_production, s.metrics.total_downtime,
                s.metrics.total_defects, s.metrics.machine_count, s.metrics.line_count])}
            />
            {nar.trend && <p className="report-text">{nar.trend}</p>}
          </>
        ) : (
          <p className="muted">Only one shift was provided, so there is no earlier shift to compare with.</p>
        )}
      </Section>

      <Section n={4} title="Production line performance">
        <div className="charts">
          <ColumnChart title="Units produced" data={byLine((l) => l.units_produced)} color="var(--accent)" />
          <ColumnChart title="Downtime (min)" data={byLine((l) => l.downtime_minutes)} color="var(--chart-warn)" />
          <ColumnChart title="Defects" data={byLine((l) => l.defects)} color="var(--chart-bad)" />
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Line</th><th className="num">Units</th><th className="num">Downtime (min)</th>
                <th className="num">Defects</th><th className="num">Machines</th><th>Rating</th><th>Assessment</th>
              </tr>
            </thead>
            <tbody>
              {lines.map((l) => {
                const a = assess[l.line];
                return (
                  <tr key={l.line}>
                    <td><strong>{l.line}</strong></td>
                    <td className="num">{l.units_produced.toLocaleString()}</td>
                    <td className="num">{l.downtime_minutes}</td>
                    <td className="num">{l.defects}</td>
                    <td className="num">{l.machine_count}</td>
                    <td>{a ? <Tag tone={RATING_TONE[a.rating]}>{a.rating}</Tag> : "—"}</td>
                    <td className="wrap">{a?.comment || "—"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Section>

      <Section n={5} title="Anomalies and operational concerns">
        {anomalies.length === 0 ? (
          <p className="muted">No anomalies were detected.</p>
        ) : (
          <div className="report-anomalies">
            <BarList title={`Anomalies by type, ${label(current)}`} data={types} color="var(--chart-bad)" />
            <div className="table-wrap">
              <table>
                <thead>
                  <tr><th>Shift</th><th>Line</th><th>Machine</th><th>Type</th><th className="num">Value</th><th>Limit</th></tr>
                </thead>
                <tbody>
                  {anomalies.map((a, i) => (
                    <tr key={i}>
                      <td>{a.shift}</td>
                      <td>{a.line}</td>
                      <td><strong>{a.machine}</strong></td>
                      <td><Tag tone="warn">{a.type}</Tag></td>
                      <td className="num">{a.value.toLocaleString()} {a.unit}</td>
                      <td className="muted">{a.limit}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </Section>

      <Section n={6} title="Recommended actions">
        {actions.length === 0 ? (
          <p className="muted">No actions are recommended.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Priority</th><th>Action</th><th>Why</th></tr></thead>
              <tbody>
                {actions.map((a, i) => (
                  <tr key={i}>
                    <td><Tag tone={PRIORITY_TONE[a.priority]}>{a.priority}</Tag></td>
                    <td className="wrap">{a.action}</td>
                    <td className="wrap muted">{a.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Section>

      <Section n={7} title="Conclusion">
        <p className="report-text">{nar.conclusion}</p>
      </Section>
    </article>
  );
}

import { useCallback, useEffect, useState } from "react";
import { Ban, CheckCircle2, Play, Plus, RotateCcw, ShieldAlert, Users, X } from "lucide-react";
import { api, sleep } from "../api.js";
import {
  AiChips, Button, Collapsible, DataTable, Field, Notice, PageHeader, Spinner, Tabs, useLabData,
} from "../components/ui.jsx";

const URGENCY = {
  "Safety Critical": { label: "Safety critical", cls: "u-safety" },
  "Production Stopping": { label: "Production stopping", cls: "u-prod" },
  Routine: { label: "Routine", cls: "u-routine" },
};
const urgencyOf = (o) => (o.safety_flag ? URGENCY["Safety Critical"] : URGENCY[o.urgency]) || { label: "Not triaged", cls: "u-none" };
const fmt = (iso) => (iso ? new Date(iso).toLocaleString() : "â€”");
const short = (iso) =>
  iso ? new Date(iso).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "â€”";

const FILTERS = {
  all: () => true,
  safety: (o) => o.safety_flag || o.urgency === "Safety Critical",
  production: (o) => !o.safety_flag && o.urgency === "Production Stopping",
  routine: (o) => !o.safety_flag && o.urgency === "Routine",
  untriaged: (o) => !o.triaged_at,
};

const APPROVAL_TONE = { "Pending Approval": "pending", Rejected: "rejected", Approved: "approved" };

function Badge({ o }) {
  const u = urgencyOf(o);
  return (
    <span className={`badge ${u.cls}`}>
      {o.safety_flag && <ShieldAlert size={12} aria-hidden />}
      {u.label}
    </span>
  );
}

function QueueTable({ orders, selected, onSelect }) {
  return (
    <div className="queue-table-wrap">
      <table className="queue-table">
        <thead>
          <tr>
            <th>Priority</th>
            <th>Work order</th>
            <th>Machine</th>
            <th className="col-crew">Recommended crew</th>
            <th>Approval</th>
            <th className="col-date">Submitted</th>
          </tr>
        </thead>
        <tbody>
          {orders.map((o) => {
            const isSel = selected === o.work_order_id;
            return (
              <tr
                key={o.work_order_id}
                className={`${urgencyOf(o).cls} ${isSel ? "selected" : ""}`}
                aria-selected={isSel}
                tabIndex={0}
                onClick={() => onSelect(o.work_order_id)}
                onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), onSelect(o.work_order_id))}
              >
                <td><Badge o={o} /></td>
                <td className="wo-id">{o.work_order_id}</td>
                <td>
                  <div className="cell-main">{o.machine_name}</div>
                  <div className="cell-sub">{o.location}</div>
                </td>
                <td className="col-crew">{o.recommended_crew || <span className="muted">Run triage</span>}</td>
                <td>
                  <span className={`status status-${APPROVAL_TONE[o.approval_status] || "none"}`}>{o.approval_status}</span>
                </td>
                <td className="nowrap muted col-date">{short(o.created_at)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function Detail({ o, crews, reviewer, act, busy, onClose }) {
  const available = crews.filter((c) => c.availability === "Available").map((c) => c.crew_name);
  const [pick, setPick] = useState(o.recommended_crew || available[0] || "");
  const [changing, setChanging] = useState(false);
  useEffect(() => {
    setPick(o.recommended_crew || available[0] || "");
    setChanging(false);
  }, [o.work_order_id, o.recommended_crew]); // eslint-disable-line
  const triaged = Boolean(o.triaged_at);
  const noReviewer = !reviewer.trim();
  const confidence = o.confidence !== null && o.confidence !== undefined ? `${Math.round(o.confidence * 100)}% confidence` : null;

  return (
    <aside className="detail" aria-label={`Work order ${o.work_order_id}`}>
      <div className="detail-head">
        <div className="detail-head-row">
          <Badge o={o} />
          <span className="wo-id">{o.work_order_id}</span>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close details"><X size={16} /></button>
        </div>
        <h2>{o.machine_name}</h2>
        <p className="muted">{o.machine_type}, {o.location}</p>
      </div>

      <div className="detail-body">
        <p className="detail-desc">{o.description}</p>
        <dl className="detail-list">
          <div><dt>Recommended crew</dt><dd>{o.recommended_crew || "Run triage first"}</dd></div>
          <div>
            <dt>Approval</dt>
            <dd>
              <span className={`status status-${APPROVAL_TONE[o.approval_status] || "none"}`}>{o.approval_status}</span>
              {o.proposal_modified_by && <span className="muted small"> Crew changed by {o.proposal_modified_by}</span>}
            </dd>
          </div>
          <div>
            <dt>Safety</dt>
            <dd>{o.safety_flag ? `Hazard flagged${o.safety_keywords.length ? `: ${o.safety_keywords.join(", ")}` : ""}` : "No safety flag"}</dd>
          </div>
          <div><dt>Triage source</dt><dd>{o.triage_source ? `${o.triage_source}${confidence ? `, ${confidence}` : ""}` : "Not triaged yet"}</dd></div>
          {o.production_impact && <div><dt>Production impact</dt><dd>{o.production_impact}</dd></div>}
          <div><dt>Submitted</dt><dd>{fmt(o.created_at)} by {o.submitted_by}</dd></div>
        </dl>
        {o.ai_reasoning && (
          <div className="detail-reasoning">
            <h3>AI reasoning</h3>
            <p>{o.ai_reasoning}</p>
          </div>
        )}
      </div>

      <div className="detail-actions">
        {noReviewer && <p className="small warn-text">Enter your reviewer name at the top to act on this order.</p>}
        <Button
          variant="primary"
          icon={CheckCircle2}
          busy={busy}
          disabled={!triaged || !o.recommended_crew || noReviewer}
          onClick={() => act(o.work_order_id, "approve")}
        >
          {triaged ? `Approve and assign to ${o.recommended_crew}` : "Run triage before approving"}
        </Button>
        {changing ? (
          <div className="crew-change">
            <select value={pick} onChange={(e) => setPick(e.target.value)} aria-label="Crew">
              {available.map((c) => <option key={c}>{c}</option>)}
            </select>
            <Button size="small" disabled={!pick || busy} onClick={async () => {
              await act(o.work_order_id, "crew", { crew: pick });
              setChanging(false);
            }}>Propose crew</Button>
            <Button size="small" variant="ghost" onClick={() => setChanging(false)}>Cancel</Button>
            <p className="muted small">Changing the crew only updates the proposal. It still needs approval.</p>
          </div>
        ) : (
          <div className="detail-actions-row">
            <Button icon={Users} disabled={noReviewer || busy} onClick={() => setChanging(true)}>Change crew</Button>
            <Button variant="ghost-danger" icon={Ban} disabled={noReviewer || busy} onClick={() => act(o.work_order_id, "reject")}>
              Reject
            </Button>
          </div>
        )}
      </div>
    </aside>
  );
}

function NewWorkOrder({ onDone, onCancel }) {
  const empty = { machine_name: "", machine_type: "", location: "", description: "", submitted_by: "Operator" };
  const [form, setForm] = useState(empty);
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  return (
    <form
      className="form-grid"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        const ok = await onDone(form);
        setBusy(false);
        if (ok) setForm(empty);
      }}
    >
      <Field label="Machine name"><input value={form.machine_name} onChange={set("machine_name")} /></Field>
      <Field label="Machine type"><input value={form.machine_type} onChange={set("machine_type")} /></Field>
      <Field label="Location"><input value={form.location} onChange={set("location")} /></Field>
      <Field label="Submitted by"><input value={form.submitted_by} onChange={set("submitted_by")} /></Field>
      <Field label="Problem description" wide>
        <textarea rows={3} value={form.description} onChange={set("description")} required />
      </Field>
      <div className="actions field-wide">
        <Button variant="primary" type="submit" busy={busy} icon={Plus}>Submit work order</Button>
        <Button variant="ghost" onClick={onCancel}>Cancel</Button>
      </div>
    </form>
  );
}

export default function Lab3({ meta }) {
  const [status] = useLabData("lab3", "/status");
  const [data, loadError, reload] = useLabData("lab3", "/dashboard");
  const [reviewer, setReviewer] = useState(() => localStorage.getItem("lab3.reviewer") ?? "Maintenance Lead");
  const [flash, setFlash] = useState(null);
  const [busyId, setBusyId] = useState(null);
  const [job, setJob] = useState(null);
  const [showNew, setShowNew] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);
  const [filter, setFilter] = useState("all");
  const [selected, setSelected] = useState(null);
  const [lower, setLower] = useState("assigned");

  useEffect(() => localStorage.setItem("lab3.reviewer", reviewer), [reviewer]);

  const call = useCallback(async (path, body, tone) => {
    try {
      const r = await api.post("lab3", path, body);
      setFlash({ tone: tone || "ok", text: r.message });
      return true;
    } catch (e) {
      setFlash({ tone: "error", text: e.message });
      return false;
    } finally {
      reload();
    }
  }, [reload]);

  const act = async (wid, action, extra = {}) => {
    setBusyId(wid);
    await call(`/work-orders/${wid}/${action}`, { reviewer, ...extra }, action === "approve" ? "ok" : "info");
    setBusyId(null);
  };

  const pollTriage = useCallback(async () => {
    for (;;) {
      const j = await api.get("lab3", "/triage");
      setJob(j);
      if (!j.running) {
        if (j.kind) setFlash({ tone: j.kind === "error" ? "error" : "ok", text: j.message });
        reload();
        return;
      }
      await sleep(800);
    }
  }, [reload]);

  useEffect(() => {
    if (data?.job?.running && !job?.running) pollTriage();
  }, [data?.job?.running]); // eslint-disable-line

  const runTriage = async () => {
    setFlash(null);
    try {
      setJob(await api.post("lab3", "/triage"));
      await pollTriage();
    } catch (e) {
      setFlash({ tone: "error", text: e.message });
    }
  };

  const queue = data?.queue || [];
  const shown = queue.filter(FILTERS[filter]);
  // Keep a valid selection: the chosen order if still visible, otherwise the first in the list.
  const current = shown.find((o) => o.work_order_id === selected) || (selected === "" ? null : shown[0]) || null;
  const m = data?.metrics;
  const running = job?.running;

  return (
    <div className="page">
      <PageHeader
        lab={meta.n}
        title={meta.title}
        status={<AiChips status={status} offlineLabel="Rules-only mode" />}
        actions={
          <>
            <label className="inline-field">
              <span>Reviewer</span>
              <input value={reviewer} onChange={(e) => setReviewer(e.target.value)} title="Recorded in the audit trail" />
            </label>
            <Button icon={Plus} onClick={() => setShowNew((s) => !s)}>New work order</Button>
            <Button icon={RotateCcw} disabled={running} onClick={() => call("/retriage", {}, "info")}
              title="Discards current proposals, including crew changes, and any unused approvals.">
              Re-triage all
            </Button>
            <Button variant="primary" icon={Play} busy={running} onClick={runTriage}>Run triage</Button>
          </>
        }
      >
        The agent classifies open work orders and proposes a crew. Nothing is assigned until a reviewer approves it.
      </PageHeader>

      {status && !status.api_key && (
        <Notice tone="warn">No ANTHROPIC_API_KEY in the lab's .env, so triage runs in rules-only mode. Safety detection still works.</Notice>
      )}
      {running && (
        <div className="progress" role="status">
          <div className="progress-bar"><span style={{ width: `${job.total ? (100 * job.done) / job.total : 5}%` }} /></div>
          <span>{job.message}</span>
        </div>
      )}
      {flash && <Notice tone={flash.tone} onClose={() => setFlash(null)}>{flash.text}</Notice>}
      {loadError && <Notice tone="error">{loadError}</Notice>}

      {showNew && (
        <section className="card">
          <div className="card-head"><h2>Submit a new work order</h2></div>
          <div className="card-body">
            <NewWorkOrder onCancel={() => setShowNew(false)} onDone={async (form) => {
              const ok = await call("/work-orders", form);
              if (ok) setShowNew(false);
              return ok;
            }} />
          </div>
        </section>
      )}

      {!data ? (
        <Spinner label="Loading the work order queueâ€¦" />
      ) : (
        <>
          <div className={`triage ${current ? "with-detail" : ""}`}>
            <section className="card queue-card">
              <Tabs label="Filter the queue" value={filter} onChange={setFilter} tabs={[
                { id: "all", label: "All open", count: queue.length },
                { id: "safety", label: "Safety critical", count: queue.filter(FILTERS.safety).length, tone: "danger" },
                { id: "production", label: "Production stopping", count: queue.filter(FILTERS.production).length, tone: "warn" },
                { id: "routine", label: "Routine", count: queue.filter(FILTERS.routine).length, tone: "ok" },
                ...(m.untriaged ? [{ id: "untriaged", label: "Not triaged", count: m.untriaged }] : []),
              ]}>
                <span>{m.awaiting_approval} awaiting approval</span>
                <span>{m.assigned} assigned</span>
              </Tabs>
              {queue.length === 0 ? (
                <p className="empty">No open work orders are waiting for assignment.</p>
              ) : shown.length === 0 ? (
                <p className="empty">No work orders match this filter.</p>
              ) : (
                <QueueTable orders={shown} selected={current?.work_order_id} onSelect={setSelected} />
              )}
              <p className="card-foot">Sorted by priority, then oldest first. Select a work order to review and act on it.</p>
            </section>
            {current && (
              <Detail o={current} crews={data.crews} reviewer={reviewer} act={act}
                busy={busyId === current.work_order_id} onClose={() => setSelected("")} />
            )}
          </div>

          <section className="card">
            <Tabs label="Records" value={lower} onChange={setLower} tabs={[
              { id: "assigned", label: "Assigned work orders", count: data.assigned.length },
              { id: "audit", label: "Audit trail" },
              { id: "crews", label: "Crews", count: data.crews.length },
            ]} />
            <div className="card-body">
              {lower === "assigned" && (
                <DataTable
                  empty="Nothing assigned yet."
                  columns={["Work order", "Machine", "Crew", "Assigned", "Approved by", "Status", "Approval ref"]}
                  rows={data.assigned.map((a) => [a.work_order_id, a.machine_name, a.assigned_crew, fmt(a.assignment_timestamp),
                    a.approved_by, a.status, a.approval_reference])}
                />
              )}
              {lower === "audit" && <DataTable rows={data.audit} limit={15} />}
              {lower === "crews" && <DataTable rows={data.crews} />}
            </div>
          </section>

          <Collapsible title="Demo utilities">
            <p className="muted small">Database: {status?.database}</p>
            <label className="check">
              <input type="checkbox" checked={confirmReset} onChange={(e) => setConfirmReset(e.target.checked)} />
              I understand this deletes all current data
            </label>
            <div className="actions">
              <Button variant="danger" disabled={!confirmReset || running}
                onClick={async () => { await call("/reset", { confirm: true }); setConfirmReset(false); }}>
                Reset demo database
              </Button>
            </div>
          </Collapsible>
        </>
      )}
    </div>
  );
}

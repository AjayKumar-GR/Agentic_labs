import { useCallback, useEffect, useState } from "react";
import { Bot, Check, Play, RotateCcw, SendHorizontal, ShieldCheck, Wand2 } from "lucide-react";
import { api, sleep } from "../api.js";
import {
  AiChips, Button, Chip, Collapsible, DataTable, Field, Markdown, Notice, PageHeader, Section, Spinner, useLabData,
} from "../components/ui.jsx";

const STEP_NAMES = {
  test_connection: "Test connection", generate_server: "Generate server", deploy_server: "Deploy",
  register_server: "Register", verify_server: "Verify",
};

function Stepper({ steps, stage }) {
  return (
    <ol className="stepper" aria-label="Build progress">
      {steps.map((s, i) => {
        const state = i < stage ? "done" : i === stage ? "current" : "todo";
        return (
          <li key={s} className={`stepper-item ${state}`} aria-current={state === "current" ? "step" : undefined}>
            <span className="stepper-dot">{state === "done" ? <Check size={14} aria-hidden /> : i + 1}</span>
            <span className="stepper-label">{s}</span>
          </li>
        );
      })}
    </ol>
  );
}

function JobSteps({ job }) {
  if (!job) return null;
  return (
    <div className="stack">
      {job.steps.length > 0 && (
        <ol className="live-log">
          {job.steps.map((s, i) => (
            <li key={i} className={s.ok ? "ok" : "fail"}>
              <strong>{s.ok ? "âœ“" : "âœ•"} {STEP_NAMES[s.name] || s.name}</strong> {s.message}
            </li>
          ))}
          {job.running && <li className="pending"><Spinner label="Agent workingâ€¦" /></li>}
        </ol>
      )}
      {job.running && job.steps.length === 0 && <Spinner label="Agent workingâ€¦" />}
      {!job.running && job.note && <Notice tone={job.ok ? "info" : "error"}><Markdown>{job.note}</Markdown></Notice>}
    </div>
  );
}

function ConnectionForm({ status, onBuild, busy }) {
  const [form, setForm] = useState(null);
  const [connString, setConnString] = useState("");
  const [parseMsg, setParseMsg] = useState(null);

  useEffect(() => {
    if (status && !form)
      setForm({ name: "my_store", db_type: "SQLite", host: "", ip: "", port: 0, database: status.sample_db,
                username: "", password: "", replace: false });
  }, [status, form]);
  if (!form) return <Spinner label="Loadingâ€¦" />;

  const sqlite = form.db_type === "SQLite";
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value }));
  const setType = (e) => {
    const t = e.target.value;
    setForm((f) => ({ ...f, db_type: t, port: status.default_ports[t], database: t === "SQLite" ? status.sample_db : "" }));
  };
  const fill = async () => {
    try {
      const p = await api.post("lab5", "/parse", { conn_string: connString });
      setForm((f) => ({ ...f, db_type: p.db_type, database: p.database || "",
        ...(p.db_type === "PostgreSQL" ? { host: p.host, ip: "", port: p.port, username: p.username || "", password: p.password || "" } : {}) }));
      setConnString("");
      setParseMsg({ tone: "ok", text: "Fields filled in below. Check them, then connect and build." });
    } catch (e) {
      setParseMsg({ tone: "error", text: e.message });
    }
  };

  return (
    <div className="stack">
      <div className="inline-form">
        <input type="password" value={connString} onChange={(e) => setConnString(e.target.value)}
          placeholder="Paste a connection string (optional), e.g. postgresql://user:password@localhost:5432/dbname"
          aria-label="Connection string" autoComplete="off" />
        <Button onClick={fill} disabled={!connString.trim()}>Fill fields</Button>
      </div>
      {parseMsg && <Notice tone={parseMsg.tone} onClose={() => setParseMsg(null)}>{parseMsg.text}</Notice>}
      <form className="form-grid" onSubmit={(e) => { e.preventDefault(); onBuild(form); }}>
        <Field label="Data source name" hint="Letters and numbers. Used to name the server.">
          <input value={form.name} onChange={set("name")} required />
        </Field>
        <Field label="Database type">
          <select value={form.db_type} onChange={setType}>
            {status.db_types.map((t) => <option key={t}>{t}</option>)}
          </select>
        </Field>
        <Field label="Server or hostname"><input value={form.host} onChange={set("host")} disabled={sqlite} placeholder="localhost" /></Field>
        <Field label="IP address (optional)"><input value={form.ip} onChange={set("ip")} disabled={sqlite} placeholder="127.0.0.1" /></Field>
        <Field label="Port"><input type="number" min={0} max={65535} value={form.port} onChange={set("port")} disabled={sqlite} /></Field>
        <Field label={sqlite ? "Database file path" : "Database name"}><input value={form.database} onChange={set("database")} required /></Field>
        <Field label="Username"><input value={form.username} onChange={set("username")} disabled={sqlite} autoComplete="off" /></Field>
        <Field label="Password"><input type="password" value={form.password} onChange={set("password")} disabled={sqlite} autoComplete="new-password" /></Field>
        <label className="check field-wide">
          <input type="checkbox" checked={form.replace} onChange={set("replace")} />
          Replace an existing server with the same name
        </label>
        {status.llm && <p className="muted small field-wide">The connection details except the password are sent to the Claude API.</p>}
        <div className="actions field-wide">
          <Button variant="primary" type="submit" icon={Wand2} busy={busy}>Connect and build</Button>
          <span className="muted small">The sample SQLite database is pre-filled so you can try the whole flow right away.</span>
        </div>
      </form>
    </div>
  );
}

function StepCard({ title, done, actionLabel, onAction, busy, error, children }) {
  return (
    <div className={`step-card ${done ? "done" : ""}`}>
      <div className="step-card-head">
        <h3>{title}</h3>
        {done ? <Chip tone="ok">Done</Chip> : onAction && <Button onClick={onAction} busy={busy}>{actionLabel}</Button>}
      </div>
      {done && children}
      {!done && error}
    </div>
  );
}

export default function Lab5({ meta }) {
  const [status] = useLabData("lab5", "/status");
  const [st, setSt] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(null);
  const [preferDocker, setPreferDocker] = useState(true);
  const [sql, setSql] = useState("");
  const [queryOut, setQueryOut] = useState(null);
  const [chatMsg, setChatMsg] = useState("Please run the remaining steps and summarise.");
  const [chat, setChat] = useState(null);
  const [registry, , reloadRegistry] = useLabData("lab5", "/registry");

  useEffect(() => { if (status) setPreferDocker(status.prefer_docker); }, [status]);

  const poll = useCallback(async () => {
    for (;;) {
      const s = await api.get("lab5", "/state");
      setSt(s);
      if (!s.job?.running) { reloadRegistry(); return s; }
      await sleep(900);
    }
  }, [reloadRegistry]);

  useEffect(() => { poll().catch((e) => setError(e.message)); }, [poll]);

  const run = async (key, fn) => {
    setBusy(key);
    setError(null);
    try {
      const s = await fn();
      if (s) setSt(s);
      if (s?.job?.running) await poll();
      reloadRegistry();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(null);
    }
  };

  const stage = st?.stage ?? 0;
  const v = st?.verify;
  const table = v?.query?.split('"')[1];
  useEffect(() => { if (table && !sql) setSql(`SELECT * FROM "${table}"`); }, [table]); // eslint-disable-line
  const err = (name) => st?.errors?.[name] && <Notice tone="error">{st.errors[name].message}</Notice>;
  const jobRunning = st?.job?.running;

  return (
    <div className="page">
      <PageHeader lab={meta.n} title={meta.title}
        status={<>
          <AiChips status={status && { llm: status.llm }} offlineLabel="Deterministic mode" />
          {status && <Chip tone={status.docker.ok ? "ok" : "warn"} title={status.docker.info}>{status.docker.ok ? `Docker ${status.docker.info}` : "Docker not running"}</Chip>}
        </>}
        actions={st && <Button icon={RotateCcw} disabled={jobRunning} onClick={() => run("reset", () => api.post("lab5", "/reset"))}>Start over</Button>}>
        Connect a database to your AI platform without writing code. The agent tests the connection, generates a
        strictly read-only MCP server, deploys, registers and verifies it.
      </PageHeader>

      {st && (
        <div className="builder-top">
          <Stepper steps={st.steps} stage={stage} />
        </div>
      )}
      {error && <Notice tone="error" onClose={() => setError(null)}>{error}</Notice>}
      {!st ? <Spinner label="Loading the builderâ€¦" /> : (
        <>
          <Section title="Connection">
            {stage >= 2 ? (
              <Notice tone="ok" title={`Connected: ${st.conn.message}`}>Tables: {st.conn.tables.join(", ") || "(none)"}</Notice>
            ) : (
              <ConnectionForm status={status} busy={busy === "build" || jobRunning}
                onBuild={(form) => run("build", () => api.post("lab5", "/build", form))} />
            )}
            {stage < 2 && <JobSteps job={st.job} />}
          </Section>

          {stage >= 2 && (
            <Section title="Build, deploy, register, verify"
              aside={<label className="check"><input type="checkbox" checked={preferDocker} onChange={(e) => setPreferDocker(e.target.checked)} />Prefer Docker</label>}>
              <JobSteps job={st.job} />
              {stage < 6 && !jobRunning && (
                <div className="actions">
                  <Button variant="primary" icon={Bot} busy={busy === "retry"} onClick={() => run("retry", () => api.post("lab5", "/retry"))}>
                    Let the agent run the remaining steps
                  </Button>
                </div>
              )}
              <div className="step-cards">
                <StepCard title="Generate MCP server" done={stage >= 3} actionLabel="Generate" busy={busy === "generate"}
                  onAction={!jobRunning && (() => run("generate", () => api.post("lab5", "/step/generate")))} error={err("generate")}>
                  <p className="muted small">Generated in {st.generated?.directory}</p>
                  <Collapsible title="View generated server.py (no secrets inside)"><pre className="code">{st.generated?.code}</pre></Collapsible>
                </StepCard>
                <StepCard title="Deploy" done={stage >= 4} actionLabel="Validate and deploy" busy={busy === "deploy"}
                  onAction={stage === 3 && !jobRunning && (() => run("deploy", () => api.post("lab5", "/step/deploy", { prefer_docker: preferDocker })))}
                  error={st.errors?.deploy && <Notice tone="error" title={st.errors.deploy.message}>{(st.errors.deploy.log || []).join(" Â· ")}</Notice>}>
                  <p>{st.deploy?.message}</p>
                  <p className="muted small">Mode: {st.deploy?.mode}</p>
                </StepCard>
                <StepCard title="Register with host" done={stage >= 5} actionLabel="Register" busy={busy === "register"}
                  onAction={stage === 4 && !jobRunning && (() => run("register", () => api.post("lab5", "/step/register")))}
                  error={st.errors?.register && (
                    <Notice tone="error">
                      {st.errors.register.message}
                      {st.errors.register.message.includes("already registered") && (
                        <div className="actions"><Button onClick={() => run("replace", () => api.post("lab5", "/replace-registration"))}>Replace existing registration</Button></div>
                      )}
                    </Notice>
                  )}>
                  <p>Registered "{st.generated?.slug}" in the host MCP registry.</p>
                  {st.claude_result && <Notice tone={st.claude_result[0] ? "info" : "warn"}>{st.claude_result[1]}</Notice>}
                </StepCard>
                <StepCard title="Verify read-only queries" done={stage >= 6} actionLabel="Run verification" busy={busy === "verify"}
                  onAction={stage === 5 && !jobRunning && (() => run("verify", () => api.post("lab5", "/step/verify")))}
                  error={(v && !v.ok && <Notice tone="error">{v.message}</Notice>) || err("verify")}>
                  <p>{v?.message}</p>
                </StepCard>
              </div>
            </Section>
          )}

          {stage >= 6 && v && (
            <Section title={`${st.generated.slug} is ready for read-only queries`} className="panel-ok">
              <p>Deployment: <strong>{st.deploy.mode}</strong>. Tools: {v.tools.map((t) => <Chip key={t}>{t}</Chip>)}</p>
              <p className="muted small">Verification query</p>
              <pre className="code">{v.query}</pre>
              <DataTable columns={v.columns} rows={v.rows} />
              <p className="sub">Write operations</p>
              <ul className="checks">
                {Object.entries(v.write_refused).map(([q, refused]) => (
                  <li key={q} className={refused ? "pass" : "fail"}>
                    <span className="check-mark" aria-hidden>{refused ? <ShieldCheck size={14} /> : "!"}</span>
                    <strong>{refused ? "Refused" : "ALLOWED"}</strong> <code>{q}</code>
                  </li>
                ))}
              </ul>
              <h3 className="sub">Try your own read-only query</h3>
              <form className="inline-form" onSubmit={(e) => { e.preventDefault(); run("query", async () => { setQueryOut(await api.post("lab5", "/query", { sql })); }); }}>
                <input value={sql} onChange={(e) => setSql(e.target.value)} aria-label="SQL query" className="mono" />
                <Button type="submit" icon={Play} busy={busy === "query"}>Run query</Button>
              </form>
              {queryOut && (queryOut.ok
                ? (queryOut.result?.columns
                  ? <DataTable columns={queryOut.result.columns} rows={queryOut.result.rows} maxHeight={360} />
                  : <pre className="code">{JSON.stringify(queryOut.result, null, 2)}</pre>)
                : <Notice tone="error">{queryOut.error}</Notice>)}
            </Section>
          )}

          {st.params && (
            <Section title="Ask the Claude agent">
              {!status?.llm ? (
                <Notice tone="info">Set ANTHROPIC_API_KEY in the lab's .env to chat with the agent. The steps above work without it.</Notice>
              ) : (
                <>
                  <form className="inline-form" onSubmit={(e) => {
                    e.preventDefault();
                    run("chat", async () => {
                      const r = await api.post("lab5", "/chat", { message: chatMsg });
                      setChat(r);
                      return r.state;
                    });
                  }}>
                    <input value={chatMsg} onChange={(e) => setChatMsg(e.target.value)} aria-label="Message to the agent" />
                    <Button type="submit" variant="primary" icon={SendHorizontal} busy={busy === "chat"} disabled={jobRunning}>Send</Button>
                  </form>
                  <p className="muted small">Query results are sent to the Claude API so the agent can answer.</p>
                  {chat && (
                    <div className="stack">
                      {chat.steps.length > 0 && <JobSteps job={{ steps: chat.steps, running: false }} />}
                      {chat.ok ? <div className="bubble bubble-agent"><Markdown>{chat.reply}</Markdown></div>
                        : <Notice tone="error">{chat.reply}</Notice>}
                    </div>
                  )}
                </>
              )}
            </Section>
          )}

          <Collapsible title={`Registered MCP servers (${registry?.length ?? 0})`}>
            <DataTable empty="No servers registered yet."
              columns={["Name", "Mode", "Tools", "Registered"]}
              rows={(registry || []).map((r) => [r.name, r.mode, r.tools.join(", "), r.registered_at ? new Date(r.registered_at).toLocaleString() : ""])} />
          </Collapsible>
        </>
      )}
    </div>
  );
}

import { useEffect, useRef, useState } from "react";
import { Bot, Code2, Database, Lightbulb, SendHorizontal, Trash2 } from "lucide-react";
import { api } from "../api.js";
import { AiChips, Button, Chip, DataTable, Markdown, Notice, PageHeader, Spinner, useLabData } from "../components/ui.jsx";

const STORE = "lab2.turns";

function QueryResult({ q, index, total }) {
  const [showSql, setShowSql] = useState(true);
  return (
    <div className="result">
      <div className="result-head">
        <span className="result-title">{total > 1 ? `Query ${index + 1}` : "Query"}</span>
        {q.ok && (
          <span className="muted small">
            {q.rows.length} row{q.rows.length === 1 ? "" : "s"}{q.truncated ? ", first 100 shown" : ""}
          </span>
        )}
        <button type="button" className="result-toggle" onClick={() => setShowSql((s) => !s)} aria-expanded={showSql}>
          <Code2 size={14} aria-hidden /> {showSql ? "Hide SQL" : "Show SQL"}
        </button>
      </div>
      {showSql && <pre className="code sql">{q.sql}</pre>}
      {!q.ok ? (
        <Notice tone="error">The query did not run: {q.error}</Notice>
      ) : q.rows.length ? (
        <DataTable columns={q.columns} rows={q.rows} limit={8} />
      ) : (
        <p className="muted small">No matching records were found.</p>
      )}
    </div>
  );
}

function Turn({ turn }) {
  return (
    <div className="turn">
      <div className="msg-user">{turn.question}</div>
      <div className="msg-agent">
        <span className="msg-avatar" aria-hidden><Bot size={16} /></span>
        <div className="msg-content">
          {turn.pending ? (
            <Spinner label="Writing and running SQLâ€¦" />
          ) : turn.error ? (
            <Notice tone="error">{turn.error}</Notice>
          ) : (
            <>
              <Markdown>{turn.answer}</Markdown>
              {turn.queries.map((q, i) => <QueryResult key={i} q={q} index={i} total={turn.queries.length} />)}
            </>
          )}
        </div>
      </div>
    </div>
  );
}

export default function Lab2({ meta }) {
  const [status, statusError] = useLabData("lab2", "/status");
  const [turns, setTurns] = useState(() => JSON.parse(sessionStorage.getItem(STORE) || "[]"));
  const [text, setText] = useState("");
  const bottom = useRef(null);
  const busy = turns.some((t) => t.pending);
  const examples = status?.examples || [];

  useEffect(() => {
    sessionStorage.setItem(STORE, JSON.stringify(turns.filter((t) => !t.pending)));
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns]);

  const ask = async (question) => {
    question = question.trim();
    if (!question || busy) return;
    setText("");
    const id = Date.now();
    setTurns((t) => [...t, { id, question, pending: true }]);
    let update;
    try {
      const r = await api.post("lab2", "/ask", { question });
      update = r.error ? { error: r.error } : { answer: r.answer, queries: r.queries };
    } catch (e) {
      update = { error: e.message };
    }
    setTurns((t) => t.map((x) => (x.id === id ? { id, question, ...update } : x)));
  };

  return (
    <div className="page page-fill">
      <PageHeader
        lab={meta.n}
        title={meta.title}
        status={<>
          <AiChips status={status} />
          {status?.permit_count !== undefined && <Chip title="Rows in the permits table">{status.permit_count} permits</Chip>}
          <Chip title="The agent can only run SELECT queries on the permits table">Read-only</Chip>
        </>}
        actions={turns.length > 0 && (
          <Button icon={Trash2} onClick={() => setTurns([])} disabled={busy}>Clear conversation</Button>
        )}
      >
        Ask about building permit applications in plain English. Every answer shows the SQL the agent ran through the
        MCP permit server and the rows it returned.
      </PageHeader>
      {status?.key_warning && <Notice tone="warn">{status.key_warning}</Notice>}
      {statusError && <Notice tone="error">{statusError}</Notice>}

      <section className="card chat" aria-label="Conversation">
        <div className="chat-log">
          {turns.length === 0 && (
            <div className="chat-empty">
              <Database size={28} aria-hidden />
              <p><strong>Ask a question about the permit database</strong></p>
              <p className="muted">
                {status?.db_error
                  ? status.db_error
                  : `The agent writes read-only SQL over ${status?.permit_count ?? "…"} permit records. Type below or start with an example.`}
              </p>
              <ul className="example-grid">
                {examples.map((q) => (
                  <li key={q}>
                    <button className="example-card" onClick={() => ask(q)} disabled={busy}>{q}</button>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {turns.map((t) => <Turn key={t.id} turn={t} />)}
          <div ref={bottom} />
        </div>
        {turns.length > 0 && examples.length > 0 && (
          <div
            className="example-row"
            aria-label="Example questions"
            onWheel={(e) => { if (Math.abs(e.deltaY) > Math.abs(e.deltaX)) e.currentTarget.scrollLeft += e.deltaY; }}
          >
            <span className="example-row-label"><Lightbulb size={14} aria-hidden /> Try</span>
            {examples.map((q) => (
              <button key={q} className="example-chip" onClick={() => ask(q)} disabled={busy} title={q}>{q}</button>
            ))}
          </div>
        )}
        <form className="chat-input" onSubmit={(e) => { e.preventDefault(); ask(text); }}>
          <input
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Ask a question, e.g. How many electrical permits are pending?"
            aria-label="Question about permits"
            disabled={busy}
          />
          <Button variant="primary" icon={SendHorizontal} type="submit" disabled={!text.trim()} busy={busy}>Ask</Button>
        </form>
      </section>    </div>
  );
}

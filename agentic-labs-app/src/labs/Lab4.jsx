import { useEffect, useState } from "react";
import { Download, Link2, Settings2 } from "lucide-react";
import { api, sleep } from "../api.js";
import {
  AiChips, Button, Chip, Collapsible, DataTable, FileDrop, Markdown, Notice, PageHeader, Segmented, Spinner,
  useLabData,
} from "../components/ui.jsx";

function Step({ n, title, done, children }) {
  return (
    <section className={`step ${done ? "step-done" : ""}`}>
      <div className="step-head">
        <span className="step-marker" aria-hidden>{n}</span>
        <h2>{title}</h2>
      </div>
      <div className="step-body">{children}</div>
    </section>
  );
}

function UrlLoader({ placeholder, onLoad, label }) {
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <form className="inline-form" onSubmit={async (e) => {
      e.preventDefault();
      setBusy(true);
      await onLoad(url);
      setBusy(false);
    }}>
      <input type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder={placeholder} aria-label={label} required />
      <Button type="submit" icon={Link2} busy={busy}>{label}</Button>
    </form>
  );
}

function WorkflowPreview({ data }) {
  const wf = data.workflow;
  return (
    <div className="stack">
      <p><strong>{wf.title}</strong></p>
      <DataTable
        columns={["Step", "Instruction", "Screens", "Inputs", "Decisions", "Notes", "Warnings"]}
        rows={wf.steps.map((s) => [s.number, s.instruction, s.screens.length, s.inputs.length, s.decisions.length, s.notes.length, s.warnings.length])}
        maxHeight={300}
      />
      <ul className="checks">
        {data.checks.map((c, i) => (
          <li key={i} className={c.passed ? "pass" : "fail"}>
            <span className="check-mark" aria-hidden>{c.passed ? "âœ“" : "!"}</span>
            <strong>{c.name}</strong> {c.detail}
          </li>
        ))}
      </ul>
      <Collapsible title="Step details, notes and warnings">
        {wf.steps.map((s) => (
          <div key={s.number} className="step-detail">
            <p><strong>Step {s.number}.</strong> {s.instruction}</p>
            <ul>
              {[["Screen", s.screens], ["Input", s.inputs], ["Decision", s.decisions], ["Note", s.notes], ["Warning", s.warnings]]
                .flatMap(([label, items]) => items.map((it, i) => (
                  <li key={label + i} className={label === "Warning" ? "warn-text" : undefined}><em>{label}:</em> {it}</li>
                )))}
            </ul>
          </div>
        ))}
      </Collapsible>
      {Object.entries(wf.sections || {}).filter(([, items]) => items.length).map(([name, items]) => (
        <Collapsible key={name} title={`Source section: ${name}`}>
          <ul>{items.map((i, k) => <li key={k}>{i}</li>)}</ul>
        </Collapsible>
      ))}
    </div>
  );
}

export default function Lab4({ meta }) {
  const [status] = useLabData("lab4", "/status");
  const [library] = useLabData("lab4", "/templates");
  const [wfMode, setWfMode] = useState("sample");
  const [tplMode, setTplMode] = useState("library");
  const [workflow, setWorkflow] = useState(null);
  const [wfError, setWfError] = useState(null);
  const [wfBusy, setWfBusy] = useState(false);
  const [uploadName, setUploadName] = useState(null);
  const [docType, setDocType] = useState("Job Aid");
  const [template, setTemplate] = useState(null);
  const [tplError, setTplError] = useState(null);
  const [tplUploadName, setTplUploadName] = useState(null);
  const [useAi, setUseAi] = useState(true);
  const [job, setJob] = useState(null);
  const [runError, setRunError] = useState(null);
  const [tab, setTab] = useState("preview");

  useEffect(() => {
    if (tplMode === "library" && library?.length && !template) setTemplate(library[0]);
  }, [library, tplMode]); // eslint-disable-line

  const loadWorkflow = async (fn) => {
    setWfBusy(true);
    setWfError(null);
    try {
      setWorkflow(await fn());
    } catch (e) {
      setWorkflow(null);
      setWfError(e.message);
    } finally {
      setWfBusy(false);
    }
  };

  const loadTemplate = async (fn) => {
    setTplError(null);
    try {
      setTemplate(await fn());
    } catch (e) {
      setTemplate(null);
      setTplError(e.message);
    }
  };

  const generate = async () => {
    setRunError(null);
    setTab("preview");
    try {
      let j = await api.post("lab4", "/generate", {
        workflow_id: workflow.id, template_id: template.id, doc_type: docType, use_ai: useAi,
      });
      setJob(j);
      while (j.running) {
        await sleep(700);
        j = await api.get("lab4", `/jobs/${j.id}`);
        setJob(j);
      }
      if (j.error) setRunError(j.error);
    } catch (e) {
      setRunError(e.message);
      setJob(null);
    }
  };

  const result = job?.result;
  const ready = workflow && template;
  const aiOn = status?.api_key && useAi;

  return (
    <div className="page">
      <PageHeader lab={meta.n} title={meta.title} status={<AiChips status={status} offlineLabel="Offline mode" />}>
        Turn a tested workflow into a document for counter staff, built on your agency's official template. Every
        source step is checked in the finished Word and PDF files.
      </PageHeader>

      <div className="steps">
        <div className="setup-grid">
        <Step n={1} title="Choose the tested workflow" done={Boolean(workflow)}>
          <Segmented label="Workflow source" value={wfMode} onChange={setWfMode}
            options={[{ value: "sample", label: "Sample workflow" }, { value: "upload", label: "Upload a file" }, { value: "url", label: "Link" }]} />
          {wfMode === "sample" && (
            <select
              aria-label="Sample workflow"
              defaultValue=""
              onChange={(e) => e.target.value && loadWorkflow(() => api.post("lab4", "/workflow/sample", { name: e.target.value }))}
            >
              <option value="" disabled>Select a sample (fictional)</option>
              {(status?.samples || []).map((s) => <option key={s}>{s}</option>)}
            </select>
          )}
          {wfMode === "upload" && (
            <FileDrop accept=".docx,.pdf,.txt" label="Workflow document (DOCX, PDF or TXT)" fileName={uploadName}
              onFile={(f) => { setUploadName(f.name); loadWorkflow(() => api.upload("lab4", "/workflow/upload", f)); }} />
          )}
          {wfMode === "url" && (
            <UrlLoader placeholder="https://â€¦ (DOCX, PDF, TXT or a web page)" label="Load workflow"
              onLoad={(url) => loadWorkflow(() => api.post("lab4", "/workflow/url", { url }))} />
          )}
          {wfBusy && <Spinner label="Reading the workflowâ€¦" />}
          {wfError && <Notice tone="error">{wfError}</Notice>}
          {workflow && !wfBusy && (
            <Notice tone="ok">Read {workflow.workflow.source_name}: {workflow.workflow.steps.length} steps extracted.</Notice>
          )}
        </Step>

        <Step n={2} title="Choose the document type" done>
          <Segmented label="Document type" value={docType} onChange={setDocType}
            options={(status?.doc_types || []).map((t) => t.name)} />
          <p className="muted small">{(status?.doc_types || []).find((t) => t.name === docType)?.hint}</p>
        </Step>

        <Step n={3} title="Select the agency template" done={Boolean(template)}>
          <Segmented label="Template source" value={tplMode} onChange={(m) => { setTplMode(m); setTemplate(m === "library" && library?.length ? library[0] : null); setTplError(null); }}
            options={[{ value: "library", label: "Approved library" }, { value: "url", label: "Template link" }, { value: "upload", label: "Upload a template" }]} />
          {tplMode === "library" && (
            <select aria-label="Approved template" value={template?.id || ""}
              onChange={(e) => setTemplate(library.find((t) => t.id === e.target.value))}>
              {(library || []).map((t) => (
                <option key={t.id} value={t.id}>{t.name}{t.fictional ? " (fictional sample)" : ""}</option>
              ))}
            </select>
          )}
          {tplMode === "upload" && (
            <FileDrop accept=".docx" label="Template (.docx)" fileName={tplUploadName}
              onFile={(f) => { setTplUploadName(f.name); loadTemplate(() => api.upload("lab4", "/templates/upload", f)); }} />
          )}
          {tplMode === "url" && (
            <UrlLoader placeholder="https://â€¦ (.docx)" label="Load template"
              onLoad={(url) => loadTemplate(() => api.post("lab4", "/templates/url", { url }))} />
          )}
          {tplError && <Notice tone="error">{tplError}</Notice>}
        </Step>
        </div>

        {workflow && <Step n={4} title="Review the workflow and template" done={Boolean(ready)}>
          <div className="grid-2 grid-wide-first">
            <div>
              <h3 className="sub">Extracted workflow</h3>
              {workflow ? <WorkflowPreview data={workflow} /> : <p className="muted">No workflow loaded yet.</p>}
            </div>
            <div>
              <h3 className="sub">Selected template</h3>
              {template ? (
                <>
                  <dl className="kv">
                    {Object.entries(template.details).map(([k, v]) => (
                      <div key={k}><dt>{k}</dt><dd>{v}</dd></div>
                    ))}
                  </dl>
                  {template.fictional && <p className="muted small">This template is a fictional sample created for the demo.</p>}
                </>
              ) : <p className="muted">No template selected yet.</p>}
            </div>
          </div>
        </Step>}

        <Step n={5} title="Generate the document" done={Boolean(result)}>
          {status?.api_key ? (
            <label className="check">
              <input type="checkbox" checked={useAi} onChange={(e) => setUseAi(e.target.checked)} />
              Use Claude to write the document ({status.model})
            </label>
          ) : (
            <Notice tone="warn">No ANTHROPIC_API_KEY in the lab's .env. The workflow will be formatted into the template without AI writing.</Notice>
          )}
          {!ready && <p className="muted">Provide {[!workflow && "a readable workflow", !template && "a template"].filter(Boolean).join(" and ")} first.</p>}
          <div className="actions">
            <Button variant="primary" icon={Settings2} disabled={!ready} busy={job?.running} onClick={generate}>
              Generate {docType.toLowerCase()}
            </Button>
            {aiOn === false && ready && <Chip>Offline formatting</Chip>}
          </div>
          {job && (job.running || job.log.length > 0) && (
            <ol className="live-log" aria-live="polite">
              {job.log.map((line, i) => <li key={i}>{line}</li>)}
              {job.running && <li className="pending"><Spinner label="Workingâ€¦" /></li>}
            </ol>
          )}
          {runError && <Notice tone="error">{runError}</Notice>}
        </Step>

        <Step n={6} title="Preview and download" done={Boolean(result)}>
          {!result ? (
            <p className="muted">The generated document will appear here.</p>
          ) : (
            <div className="stack">
              {result.mode === "offline" && <Notice tone="info">Generated in offline mode. The text is the source wording formatted into the template.</Notice>}
              {result.all_steps_confirmed ? (
                <Notice tone="ok">Validation confirmed: all {result.step_count} source steps are present, in order, in the Word and PDF files, and the required template sections are present.</Notice>
              ) : (
                <Notice tone="error">Validation did not fully pass. Review the problems below before publishing this document.</Notice>
              )}
              {result.repaired_steps.length > 0 && (
                <Notice tone="warn">Steps {result.repaired_steps.join(", ")} were restored word for word from the source because the AI text did not keep every detail.</Notice>
              )}
              {result.notes.map((n, i) => <Notice key={i} tone="warn">{n}</Notice>)}
              <div className="actions">
                <a className="btn btn-primary" href={api.fileUrl("lab4", `/files/${encodeURIComponent(result.docx)}`)} download>
                  <Download size={16} aria-hidden /><span>Download Word (.docx)</span>
                </a>
                <a className="btn btn-secondary" href={api.fileUrl("lab4", `/files/${encodeURIComponent(result.pdf)}`)} download>
                  <Download size={16} aria-hidden /><span>Download PDF</span>
                </a>
              </div>
              <p className="muted small">Saved in {result.output_dir}</p>
              <Segmented label="Result view" value={tab} onChange={setTab}
                options={[{ value: "preview", label: "Document preview" }, { value: "validation", label: "Validation report" }, { value: "log", label: "Agent log" }]} />
              {tab === "preview" && <div className="doc-preview"><Markdown>{result.preview}</Markdown></div>}
              {tab === "validation" && (
                <ul className="checks">
                  {result.checks.map((c, i) => (
                    <li key={i} className={c.passed ? "pass" : "fail"}>
                      <span className="check-mark" aria-hidden>{c.passed ? "âœ“" : "âœ•"}</span>
                      <strong>{c.name}</strong> {c.detail}
                    </li>
                  ))}
                </ul>
              )}
              {tab === "log" && (
                <>
                  <pre className="code">{result.log.join("\n")}</pre>
                  <p className="muted small">Template placement: {Object.entries(result.placed).map(([k, v]) => `${k} to ${v}`).join(", ")}</p>
                </>
              )}
            </div>
          )}
        </Step>
      </div>
    </div>
  );
}

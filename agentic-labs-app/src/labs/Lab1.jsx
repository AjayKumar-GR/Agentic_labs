import { useState } from "react";
import { Download, FileSpreadsheet, History, Sparkles, Trash2, X } from "lucide-react";
import { api } from "../api.js";
import {
  AiChips, Button, Collapsible, DataTable, FileDrop, Markdown, Notice, PageHeader, Section, Spinner, useLabData,
} from "../components/ui.jsx";
import ShiftReportView from "../components/ShiftReportView.jsx";

const readText = (file) => file.text().then((t) => t.replace(/^ï»¿/, ""));
const MAX_FILES = 20;

/** Quick look at a CSV for the file list: data rows and the shifts it holds. The agent does the real check. */
function peek(text) {
  const lines = text.split(/\r?\n/).filter((l) => l.trim());
  const header = (lines[0] || "").split(",").map((h) => h.trim().toLowerCase());
  const di = header.indexOf("shift_date");
  const ni = header.indexOf("shift_name");
  const rows = Math.max(lines.length - 1, 0);
  if (di < 0 || ni < 0) return { rows, shifts: [], note: "shift_date or shift_name column not found" };
  const shifts = [...new Set(lines.slice(1).map((l) => {
    const c = l.split(",");
    return `${(c[di] || "").trim()} ${(c[ni] || "").trim()}`.trim();
  }).filter(Boolean))].sort();
  return { rows, shifts };
}

export default function Lab1({ meta }) {
  const [status] = useLabData("lab1", "/status");
  const [history, , reloadHistory] = useLabData("lab1", "/reports");
  const [files, setFiles] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [fileErrors, setFileErrors] = useState(null);
  const [result, setResult] = useState(null);
  const [opened, setOpened] = useState(null);

  const resetResult = () => {
    setResult(null);
    setFileErrors(null);
    setError(null);
  };

  // A file with the same name replaces the earlier one.
  const addFiles = (added) => setFiles((list) => {
    const next = [...list];
    for (const f of added) {
      const i = next.findIndex((x) => x.name === f.name);
      if (i >= 0) next[i] = f;
      else next.push(f);
    }
    return next.slice(0, MAX_FILES);
  });

  const addFile = async (file) => {
    resetResult();
    if (!/\.csv$/i.test(file.name)) {
      setError(`${file.name} is not a CSV file.`);
      return;
    }
    const text = await readText(file);
    addFiles([{ name: file.name, text, ...peek(text) }]);
  };

  const removeFile = (name) => {
    resetResult();
    setFiles((list) => list.filter((f) => f.name !== name));
  };

  const loadSamples = async () => {
    resetResult();
    try {
      const samples = await api.get("lab1", "/samples");
      setFiles(samples.map((s) => ({ name: s.name, text: s.text, sample: true, ...peek(s.text) })));
    } catch (e) {
      setError(e.message);
    }
  };

  const generate = async () => {
    resetResult();
    if (!files.length) {
      setError("Add at least one shift CSV file first.");
      return;
    }
    setBusy(true);
    try {
      const r = await api.post("lab1", "/report", { files: files.map(({ name, text }) => ({ name, text })) });
      if (r.file_errors?.length) setFileErrors(r.file_errors);
      else {
        setResult(r);
        reloadHistory();
      }
    } catch (e) {
      setError(`Report not generated: ${e.message}`);
    } finally {
      setBusy(false);
    }
  };

  const openReport = async (name) => {
    try {
      setOpened(await api.get("lab1", `/reports/${encodeURIComponent(name)}`));
    } catch (e) {
      setError(e.message);
    }
  };

  const download = (name, content) => {
    const url = URL.createObjectURL(new Blob([content], { type: "text/markdown" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: name });
    a.click();
    URL.revokeObjectURL(url);
  };

  const shiftsInFiles = new Set(files.flatMap((f) => f.shifts)).size;

  return (
    <div className="page">
      <PageHeader lab={meta.n} title={meta.title} status={<AiChips status={status} />}
        actions={<Button icon={FileSpreadsheet} onClick={loadSamples} disabled={busy}>Use sample files</Button>}>
        Upload one or more shift CSV files. Claude checks them, calculates the metrics, compares the latest shift with
        the one before, flags anomalies and writes the report.
      </PageHeader>

      <Section title="Shift data"
        aside={files.length > 0 && (
          <Button variant="ghost" size="small" icon={Trash2} disabled={busy} onClick={() => { resetResult(); setFiles([]); }}>
            Remove all
          </Button>
        )}>
        <FileDrop accept=".csv" multiple label="Add shift CSV files" onFile={addFile} />
        <p className="muted small">
          One file gives a single-shift summary. Add more to compare shifts; a file may also hold several shifts.
          Columns: shift_date, shift_name, line, machine, units_produced, downtime_minutes, defects.
        </p>

        {files.length > 0 && (
          <div className="table-wrap">
            <table className="file-table">
              <thead>
                <tr><th>File</th><th className="num">Rows</th><th>Shifts found</th><th aria-label="Remove" /></tr>
              </thead>
              <tbody>
                {files.map((f) => (
                  <tr key={f.name}>
                    <td>
                      <span className="file-name"><FileSpreadsheet size={14} aria-hidden /> {f.name}</span>
                      {f.sample && <span className="muted small"> (sample)</span>}
                    </td>
                    <td className="num">{f.rows}</td>
                    <td className="wrap">{f.note ? <span className="warn-text">{f.note}</span> : f.shifts.join(", ") || "â€”"}</td>
                    <td className="cell-action">
                      <button type="button" className="icon-btn" aria-label={`Remove ${f.name}`} onClick={() => removeFile(f.name)} disabled={busy}>
                        <X size={15} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="actions">
          <Button variant="primary" icon={Sparkles} busy={busy} disabled={!files.length} onClick={generate}>
            Generate shift report
          </Button>
          {files.length > 0 && (
            <span className="muted small">
              {files.length} file{files.length === 1 ? "" : "s"}, {shiftsInFiles} shift{shiftsInFiles === 1 ? "" : "s"}
              {shiftsInFiles === 1 ? " (summary only, no comparison)" : ""}
            </span>
          )}
        </div>
        {busy && <Spinner label="Claude is reading, checking and analysing the filesâ€¦" />}
        {error && <Notice tone="error">{error}</Notice>}
        {fileErrors && (
          <Notice tone="error" title="The agent found problems in the files">
            <ul>{fileErrors.map((p) => <li key={p}>{p}</li>)}</ul>
          </Notice>
        )}
      </Section>

      {result && (
        <>
          <Notice tone="ok">Report generated and saved as {result.file_name}.</Notice>
          <ShiftReportView result={result} onDownload={() => download(result.file_name, result.report)} />
        </>
      )}
      <Section title="Saved reports">
        {!history ? (
          <Spinner label="Loadingâ€¦" />
        ) : history.length === 0 ? (
          <p className="muted">No reports yet. Generated reports are saved in the lab's reports folder.</p>
        ) : (
          <DataTable
            columns={["Report", "Created"]}
            rows={history.map((h) => [
              <button key={h.name} className="link" onClick={() => openReport(h.name)}>
                <History size={14} aria-hidden /> {h.name}
              </button>,
              new Date(h.created).toLocaleString(),
            ])}
            limit={5}
          />
        )}
        {opened && (
          <Collapsible title={opened.name} defaultOpen key={opened.name}>
            <div className="actions">
              <Button icon={Download} onClick={() => download(opened.name, opened.content)}>Download</Button>
              <Button variant="ghost" onClick={() => setOpened(null)}>Close</Button>
            </div>
            <Markdown>{opened.content}</Markdown>
          </Collapsible>
        )}
      </Section>
    </div>
  );
}

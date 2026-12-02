import { isValidElement, useCallback, useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Link } from "react-router-dom";
import {
  AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, Info, LayoutGrid, Loader2, Upload, XCircle,
} from "lucide-react";
import { api } from "../api.js";
import { useHealthState } from "../health.js";
import { LAB_META } from "../labs/meta.js";

export function Brand() {
  return (
    <Link to="/" className="brand" aria-label="Agentic Labs home">
      <span className="brand-mark" aria-hidden>
        <span />
        <span />
      </span>
      <span className="brand-name">Agentic Labs</span>
    </Link>
  );
}

export function Led({ state }) {
  const label = state === undefined ? "checking" : state ? "running" : "offline";
  return <span className={`led led-${label}`} title={`Service ${label}`} aria-label={`Service ${label}`} />;
}

/** Dropdown in the lab top bar for jumping straight to another lab. */
function LabSwitcher({ current }) {
  const health = useHealthState();
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const close = (e) => {
      if (e.type === "keydown" ? e.key === "Escape" : !ref.current?.contains(e.target)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);
  return (
    <div className="switcher" ref={ref}>
      <button type="button" className="switcher-btn" aria-expanded={open} aria-haspopup="menu" onClick={() => setOpen((o) => !o)}>
        Switch lab <ChevronDown size={15} aria-hidden />
      </button>
      {open && (
        <div className="switcher-menu" role="menu">
          {LAB_META.map((l) => (
            <Link key={l.id} to={l.path} role="menuitem" className={`switcher-item ${l.n === current ? "current" : ""}`}
              onClick={() => setOpen(false)} aria-current={l.n === current ? "page" : undefined}>
              <span className="switcher-num">{l.n}</span>
              <span className="switcher-text">
                <strong>{l.title}</strong>
                <span>{l.pattern}</span>
              </span>
              <Led state={health[l.id]} />
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}

/**
 * Lab page chrome: a slim top bar (brand, breadcrumb, service state, lab switcher)
 * and a page header with the title, description, status and the page's main actions.
 */
export function PageHeader({ lab, title, children, status, actions }) {
  const health = useHealthState();
  const meta = LAB_META.find((l) => l.n === lab);
  const state = meta ? health[meta.id] : undefined;
  return (
    <>
      <header className="appbar">
        <div className="appbar-inner">
          <Brand />
          <nav className="crumbs" aria-label="Breadcrumb">
            <Link to="/"><LayoutGrid size={14} aria-hidden /> All labs</Link>
            <ChevronRight size={14} aria-hidden className="crumb-sep" />
            <span aria-current="page">Lab {lab}</span>
          </nav>
          <div className="appbar-end">
            {status && <div className="appbar-status">{status}</div>}
            <span className="svc">
              <Led state={state} />
              {state === undefined ? "Checking" : state ? "Service running" : "Service offline"}
            </span>
            <LabSwitcher current={lab} />
          </div>
        </div>
      </header>
      <div className="page-head">
        <div className="page-head-main">
          <h1>{title}</h1>
          {children && (
            <p className="page-head-desc" title={typeof children === "string" ? children : undefined}>{children}</p>
          )}
        </div>
        {actions && <div className="page-head-actions">{actions}</div>}
      </div>
    </>
  );
}

export function Chip({ tone = "neutral", children, title }) {
  return (
    <span className={`chip chip-${tone}`} title={title}>
      {tone !== "neutral" && <span className="chip-dot" aria-hidden />}
      {children}
    </span>
  );
}

/** Standard AI status tags for a lab header. */
export function AiChips({ status, offlineLabel = "No API key" }) {
  if (!status) return <Chip>Checking AI status…</Chip>;
  const key = status.api_key ?? status.llm;
  return (
    <>
      <Chip tone={key ? "ok" : "warn"}>{key ? "Claude connected" : offlineLabel}</Chip>
      {status.model && <Chip title="Model used by this lab">{status.model}</Chip>}
    </>
  );
}

/** Underlined tabs. Each tab: {id, label, count?}. */
export function Tabs({ tabs, value, onChange, label, children }) {
  return (
    <div className="tabs-bar">
      <div className="tabs" role="tablist" aria-label={label}>
        {tabs.map((t) => (
          <button key={t.id} type="button" role="tab" aria-selected={value === t.id}
            className={`tab ${value === t.id ? "active" : ""} ${t.tone ? `tab-${t.tone}` : ""}`} onClick={() => onChange(t.id)}>
            {t.label}
            {t.count !== undefined && <span className="tab-count">{t.count}</span>}
          </button>
        ))}
      </div>
      {children && <div className="tabs-aside">{children}</div>}
    </div>
  );
}

const NOTICE_ICONS = { ok: CheckCircle2, error: XCircle, warn: AlertTriangle, info: Info };

export function Notice({ tone = "info", title, children, onClose }) {
  const Icon = NOTICE_ICONS[tone] || Info;
  return (
    <div className={`notice notice-${tone}`} role={tone === "error" ? "alert" : "status"}>
      <Icon size={18} aria-hidden className="notice-icon" />
      <div className="notice-body">
        {title && <strong>{title}</strong>}
        {children && <div>{children}</div>}
      </div>
      {onClose && (
        <button className="notice-close" onClick={onClose} aria-label="Dismiss">
          ×
        </button>
      )}
    </div>
  );
}

export function Button({ variant = "secondary", size, busy, children, icon: Icon, ...props }) {
  return (
    <button className={`btn btn-${variant}${size === "small" ? " btn-small" : ""}`} {...props} disabled={busy || props.disabled}>
      {busy ? <Loader2 size={16} className="spin" aria-hidden /> : Icon ? <Icon size={16} aria-hidden /> : null}
      <span>{children}</span>
    </button>
  );
}

export function Spinner({ label }) {
  return (
    <div className="spinner-row" role="status">
      <Loader2 size={18} className="spin" aria-hidden />
      <span>{label}</span>
    </div>
  );
}

export function Metric({ label, value, tone, sub }) {
  return (
    <div className={`metric ${tone ? `metric-${tone}` : ""}`}>
      <span className="metric-value">{value ?? "—"}</span>
      <span className="metric-label">{label}</span>
      {sub && <span className="metric-sub">{sub}</span>}
    </div>
  );
}

export function Section({ title, aside, children, className = "" }) {
  return (
    <section className={`section ${className}`}>
      {(title || aside) && (
        <div className="section-head">
          {title && <h2>{title}</h2>}
          {aside && <div className="section-aside">{aside}</div>}
        </div>
      )}
      {children}
    </section>
  );
}

const pretty = (key) => String(key).replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());

/**
 * Table from either {columns, rows: [[...]]} or rows: [{...}].
 * Short values never wrap; long text wraps. With `limit`, only the first rows show
 * until the reader asks for all of them, so tables never need their own scrollbar.
 */
export function DataTable({ columns, rows, empty = "No rows.", maxHeight, limit }) {
  const [all, setAll] = useState(false);
  if (!rows || rows.length === 0) return <p className="muted">{empty}</p>;
  const objectRows = !Array.isArray(rows[0]);
  const cols = columns || (objectRows ? Object.keys(rows[0]) : rows[0].map((_, i) => `Column ${i + 1}`));
  const shown = limit && !all ? rows.slice(0, limit) : rows;
  return (
    <div className="table-block">
      <div className="table-wrap" style={maxHeight ? { maxHeight } : undefined}>
        <table>
          <thead>
            <tr>
              {cols.map((c, j) => (
                <th key={c} className={typeof (objectRows ? rows[0][c] : rows[0][j]) === "number" ? "num" : undefined}>
                  {objectRows ? pretty(c) : c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.map((r, i) => (
              <tr key={i}>
                {cols.map((c, j) => {
                  const v = objectRows ? r[c] : r[j];
                  if (isValidElement(v)) return <td key={c}>{v}</td>;
                  const text = v === null || v === undefined ? null : String(v);
                  const cls = typeof v === "number" ? "num" : text && text.length > 40 ? "wrap" : undefined;
                  return (
                    <td key={c} className={cls}>
                      {text === null ? <span className="muted">—</span> : text}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {limit && rows.length > limit && (
        <button type="button" className="table-more" onClick={() => setAll((a) => !a)}>
          {all ? "Show fewer rows" : `Show all ${rows.length} rows`}
        </button>
      )}
    </div>
  );
}

export function Markdown({ children }) {
  return (
    <div className="prose">
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{children || ""}</ReactMarkdown>
    </div>
  );
}

export function Field({ label, hint, children, wide }) {
  return (
    <label className={`field ${wide ? "field-wide" : ""}`}>
      <span className="field-label">{label}</span>
      {children}
      {hint && <span className="field-hint">{hint}</span>}
    </label>
  );
}

export function Segmented({ value, onChange, options, label }) {
  return (
    <div className="segmented" role="radiogroup" aria-label={label}>
      {options.map((o) => {
        const v = typeof o === "string" ? o : o.value;
        const text = typeof o === "string" ? o : o.label;
        return (
          <button
            key={v}
            type="button"
            role="radio"
            aria-checked={value === v}
            className={value === v ? "active" : ""}
            onClick={() => onChange(v)}
          >
            {text}
          </button>
        );
      })}
    </div>
  );
}

/** File picker with drag and drop. With `multiple`, onFile is called once per file. */
export function FileDrop({ accept, onFile, label, fileName, multiple }) {
  const input = useRef(null);
  const [over, setOver] = useState(false);
  const take = (list) => {
    const all = Array.from(list || []);
    (multiple ? all : all.slice(0, 1)).forEach((f) => onFile(f));
  };
  return (
    <div
      className={`filedrop ${over ? "over" : ""} ${fileName ? "has-file" : ""}`}
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        take(e.dataTransfer.files);
      }}
    >
      <Upload size={18} aria-hidden />
      <div>
        <div className="filedrop-label">{fileName || label}</div>
        <div className="filedrop-hint">
          {fileName ? "Drop another file to replace it" : `Drop ${multiple ? "files" : "a file"} here or browse (${accept})`}
        </div>
      </div>
      <button type="button" className="btn btn-secondary btn-small" onClick={() => input.current?.click()}>
        Browse
      </button>
      <input
        ref={input}
        type="file"
        accept={accept}
        multiple={multiple}
        hidden
        onChange={(e) => {
          take(e.target.files);
          e.target.value = "";
        }}
      />
    </div>
  );
}

export function Collapsible({ title, children, defaultOpen = false }) {
  return (
    <details className="collapsible" open={defaultOpen}>
      <summary>{title}</summary>
      <div className="collapsible-body">{children}</div>
    </details>
  );
}

/** Load data from a lab endpoint; returns [data, error, reload]. */
export function useLabData(lab, path) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const load = useCallback(async () => {
    try {
      setData(await api.get(lab, path));
      setError(null);
    } catch (e) {
      setError(e.message);
    }
  }, [lab, path]);
  useEffect(() => {
    load();
  }, [load]);
  return [data, error, load, setData];
}

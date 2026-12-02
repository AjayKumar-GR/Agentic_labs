# Lab 4 — Citizen Service Job Aid Generator

An Agentic AI application that turns a **tested workflow** (DOCX, PDF, TXT or a link) into a
professional **Job Aid, User Manual or Training Document** for counter staff, built on an
**agency Word template**. It produces a Word file and a PDF and *proves* (by re-opening the
saved files) that every source step is included, in order.

> All sample templates and workflows are **fictional**. No real agency name, logo or policy is used.

## Project structure

```
Lab4_Citizen_Service_Job_Aid_Generator/
├── app.py                       Streamlit UI (6 guided steps)
├── agent/
│   ├── instructions.md          The agent's rules (its system prompt) - read this first
│   ├── document_agent.py        The agent loop: plan -> generate -> check -> correct -> repair
│   └── pipeline.py              Agent + Word/PDF generation + file validation
├── core/
│   ├── models.py                Step / Workflow / TemplateInfo data classes + error types
│   ├── workflow_extractor.py    DOCX / PDF / TXT / URL  ->  structured steps (rule-based)
│   ├── template_manager.py      Template library, upload, URL, structure analysis
│   ├── document_generator.py    Content -> blocks -> filled Word template + PDF
│   └── document_validator.py    Proves every step survived (content, DOCX and PDF)
├── templates/approved_templates/  Two FICTIONAL agency templates (.docx)
├── data/sample_workflows/         Fictional tested workflows (TXT, DOCX, DOCX table, PDF)
├── scripts/build_samples.py       Re-creates the templates and sample workflows
├── tests/                         pytest suite
├── docs/demo_guide.md             Beginner demo script
├── output/                        Generated files land here
├── .env.example  .env  .gitignore  requirements.txt
```

Differences from the suggested layout (and why): `core/models.py` holds the shared data types so
every module agrees on what a "step" is; `agent/pipeline.py` keeps orchestration out of the UI and
makes it testable; `scripts/build_samples.py` regenerates the demo assets reproducibly.

## How the agent works

An agent is more than one prompt: it **acts, checks its own work and corrects it**.

1. **Read (no AI).** `workflow_extractor.py` parses the file with plain rules into numbered
   `Step` objects (instruction, screens, inputs, decisions, notes, warnings). This is the
   **ground truth** — the AI never decides how many steps exist.
2. **Generate (AI).** `document_agent.py` sends Claude the extracted steps + the full source
   text + the document type + the template's sections, following `instructions.md`.
   Claude is instructed to answer by calling the `submit_document` tool, so the reply is
   structured JSON. The call cannot be forced (`claude-sonnet-5-5` rejects that), so a
   free-text reply is reported as an error.
3. **Check.** `validate_content()` compares the AI output to the ground truth: every step
   present? same order? no invented steps? are all notes/warnings/inputs/screens/decisions
   still there (key-word coverage ≥ 60 %)? Has any "not" / "never" been dropped or added?
4. **Correct.** If something is wrong, the validator's findings are sent back to Claude
   ("Missing step 7") for up to 2 retry rounds.
5. **Repair.** If Claude still fails, the offending steps are restored **word-for-word from
   the source** and a note is added under "Gaps in the Source Workflow". The UI reports this.
6. **Build files + validate again.** Word and PDF are written, re-opened from disk and
   checked again. The UI only shows the green "all steps confirmed" message when every check passed.

The agent is told never to invent policies, fees, button names or steps; missing information
is listed under `missing_information` instead.

**Offline mode:** with no API key, step 2 is replaced by a plain-Python formatter (source
wording poured into the template). Everything else — template filling, validation, files —
works identically, and the UI says clearly that no AI was used.

## How templates work

A template is a normal `.docx`. The generator **opens it and fills it** — it never creates a
new unrelated document — so the header, footer, logo, tables, fonts, colours, margins and
heading styles come straight from the template.

Two conventions are supported and can be mixed:

| Convention | Example | Used by |
|---|---|---|
| **Placeholders** | A paragraph containing only `{{STEPS}}`; inline `{{TITLE}}`, `{{DATE}}`, `{{DOC_TYPE}}`, `{{SOURCE_NAME}}`, `{{ORGANIZATION}}` (also in tables, headers, footers) | *Motor Services Job Aid Template* |
| **Headings** | Headings such as "Purpose", "4. Procedure", "Common Problems"; bracketed guidance text like `[Insert steps here]` is replaced | *County Service Bureau Standard Guide* |

Section placeholders: `PURPOSE, AUDIENCE, PREREQUISITES, STEPS, NOTES_WARNINGS,
TROUBLESHOOTING, TIPS, MISSING_INFO`. If a template has no place for a section that has
content (for example the County template has no "Tips"), it is **appended at the end** in the
template's heading style and a notice is shown. A template with no recognisable sections at all
still receives every step (appended).

To use your own template: add `{{...}}` placeholders, or just use headings with normal words
(Purpose, Audience, Prerequisites, Procedure, Warnings, Troubleshooting, Tips). Then upload it
in the app or drop it in `templates/approved_templates/`.

**Limitations (honest list):**
- Only `.docx` templates (not `.dotx`/`.doc`).
- Steps are written as formatted paragraphs ("Step 3: ..."), not as template-specific table rows.
- Content controls (Word form fields) and text boxes are not filled.
- The **PDF** is drawn separately with ReportLab, using the template's organisation name, logo,
  accent colour, section headings and section order — it is *closest-match branding*, not a
  pixel-exact copy of the Word layout. For an exact PDF of the Word file, use Word's "Save as PDF".
- Word auto-numbered lists in a **source** workflow are recovered only for the "List Number" style.
- Scanned (image-only) PDFs contain no text and are rejected with a clear message.

## How the Word and PDF files are made

`document_generator.build_sections()` turns the content into neutral *blocks* (paragraph,
bullet, step heading, labelled line…). Then:
- `generate_docx()` opens the template with **python-docx**, replaces fields, and inserts the
  blocks before each placeholder / after each matched heading.
- `generate_pdf()` draws the same blocks with **ReportLab**.

Because both come from the same blocks, they always contain the same text.

## Validation (what is actually checked)

| Check | Where |
|---|---|
| Source readable, steps extracted, numbering consistent | `validate_workflow` |
| Every source step present / none invented / none duplicated / same order | `validate_content`, `validate_docx`, `validate_pdf` |
| Each step's instruction, notes, warnings, inputs, screens, decisions still there | all three |
| Negations ("not", "never", "don't" ...) in a step not dropped or added | `validate_content` (per sentence); `validate_docx`, `validate_pdf` (dropped only, by count) |
| Required template sections present | `validate_docx`, `validate_pdf` |
| No unfilled `{{fields}}` left | `validate_docx` |
| Word file re-opens; PDF re-opens and has pages | `validate_docx`, `validate_pdf` |

"Present" means the `Step N:` marker exists and ≥ 60 % of the source step's key words appear
inside *that step's* part of the file. This tolerates rewording but catches dropped or altered
content. It does **not** understand meaning: a swapped word ("before" → "after"), a changed value
inside a long sentence, or an altered troubleshooting line can still pass. It is **not** a substitute
for a human review before publishing.

## Installation (Windows PowerShell)

```powershell
cd Lab4_Citizen_Service_Job_Aid_Generator
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

(If `pip.exe` is blocked by your organisation, `python -m pip` as above still works.
You do not need to "activate" the venv if you call `.\.venv\Scripts\python.exe` directly.)

## API configuration

1. Get a key at <https://console.anthropic.com/>.
2. Open `.env` (copy of `.env.example`) and set:
   ```
   ANTHROPIC_API_KEY=sk-ant-...
   ANTHROPIC_MODEL=
   ```
   Leave `ANTHROPIC_MODEL` blank for the default `claude-sonnet-5-5`.
3. Restart the app. The sidebar shows "API key found". `.env` is git-ignored; never share it.

## Run the app

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open <http://localhost:8501>.

## Supported formats

| Input | Formats |
|---|---|
| Workflow | `.docx` (paragraphs, headings, Word numbered lists, step tables), `.pdf` (text-based), `.txt`, or a URL to any of these or a web page (`<ol>` lists keep their numbers) |
| Template | `.docx` from the approved library, a URL, or an upload |
| Output | `.docx` and `.pdf` |

Recognised step formats: `Step 3: ...`, `3. ...`, `3) ...`, `3.1 ...`, and `Step 3` followed by a title on the next line.
Recognised labels inside a step: `Note:`, `Warning:`/`Caution:`/`Important:`, `Screen:`, `Input:`/`Required input:`/`Enter:`, `Decision:` or a line starting with `If ...`.
Named sections: Purpose, Audience, Prerequisites, Troubleshooting, Tips.

## Testing

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Tests cover extraction (TXT/DOCX/PDF/table/URL), invalid and corrupt files, template loading and
selection, DOCX and PDF generation, header/footer/logo/style preservation, missing/reordered/invented
step detection, the agent's correction and repair loop (with a fake Anthropic client — no network,
no key needed), and API error handling. The real Claude call itself is **not** exercised by the
tests; it needs your key.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `pip.exe ... blocked by an Application Control policy` | Use `python -m pip ...` |
| Sidebar says "No ANTHROPIC_API_KEY" | Fill `.env`, then restart Streamlit |
| "API key was rejected" | Key is wrong/expired; check `.env` has no quotes or spaces |
| "Model ... was not found" | Clear `ANTHROPIC_MODEL` or set a valid model id |
| "No workflow steps were found" | Number the steps (`Step 1:` or `1.`) in the source |
| "PDF contains no extractable text" | The PDF is a scan; use a text-based PDF or DOCX |
| Validation panel shows red items | Read the item: it names the step. Fix the source/template, or review the restored steps |
| Port 8501 busy | `... streamlit run app.py --server.port 8502` |
| Word says the file is damaged | Please report it — the test-suite re-opens every output, and Word opened all test outputs during development |

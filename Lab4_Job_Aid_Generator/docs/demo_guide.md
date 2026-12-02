# Demo Guide (beginner friendly, ~10 minutes)

Goal: show that the agent turns a tested workflow into a template-based document **and proves
no step was lost**.

## Before you start
1. `cd Lab4_Citizen_Service_Job_Aid_Generator`
2. `.\.venv\Scripts\python.exe -m streamlit run app.py`
3. Open <http://localhost:8501>.
4. Look at the sidebar: *API key found* = AI mode. *No ANTHROPIC_API_KEY* = offline mode
   (still a full demo; say "AI writing is switched off, everything else is real").

## Script

**1. Choose the workflow (Step 1).**
Pick *Use a sample workflow* → `vehicle_renewal_workflow.txt`.
Say: "This is the tested online renewal workflow. 12 steps, with notes and warnings."

**2. Document type (Step 2).** Start with **Job Aid**. (Try the other two later.)

**3. Template (Step 3).** *Approved template library* →
*Motor Services Job Aid Template (Fictional)*.

**4. Preview (Step 4).** Point out:
- The left table: 12 steps, with counts of Screens / Inputs / Decisions / Notes / Warnings.
  "The app found every step *before* any AI is involved — this is the ground truth."
- Open *Step details* and show Step 2's warning ("Do not choose Self Service").
- The right table: sections the template provides, header/footer/logo = Yes.

**5. Generate (Step 5).** Click **Generate document**. Read the live log aloud:
`PLAN → GENERATE → CHECK → GENERATE FILES → VALIDATE FILES → DONE`.

**6. Results (Step 6).**
- Green banner: "Validation confirmed: all 12 source steps…". Explain it only appears if every check passed.
- Open **Validation report**: each line is a real check.
- Download the **Word** file and open it: show the logo, header, footer page number, the table at the
  top and heading colours — all from the template.
- Download the **PDF**: same content, same branding.

## Show the template matters
Repeat with *County Service Bureau Standard Guide (Fictional)*. Different fonts, colours and
headings. A notice says the template has no "Tips" section, so Tips was appended at the end.

## Show the other inputs
- Workflow: upload `vehicle_renewal_workflow.pdf`, `.docx`, `address_change_table_workflow.docx`
  or `lost_sticker_workflow.txt` (a different numbering style).
- Template: *Upload a template* → any `.docx` with headings like "Purpose" and "Procedure".

## Show the error handling
- Upload a `.txt` containing no numbered steps → red message "No workflow steps were found".
- Upload a renamed text file as `.docx` → "The Word file could not be opened".

## Talking points for learning Agentic AI
- **Perceive:** the extractor reads the source (rule-based, deterministic).
- **Reason/Act:** Claude writes structured content via a tool call.
- **Check:** the validator compares the output to the ground truth.
- **Correct:** failures are sent back to Claude; if it still fails, the code restores the step from the source.
- **Report honestly:** the UI states what was repaired and never says "complete" unless validation passed.

## Optional: see the safety net work
Run `.\.venv\Scripts\python.exe -m pytest tests/test_agent.py -v`. `test_persistent_omission_is_repaired_verbatim_from_source`
simulates an AI that drops step 3, deletes a warning and changes step 9 — and shows the pipeline
still ends with all 12 steps intact.

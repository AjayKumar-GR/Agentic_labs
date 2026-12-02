# Design Brief (optional – for Claude Design)

> The working UI in `app.py` was built in plain Streamlit. This brief is a separate document you can paste into Claude Design to explore a more polished visual design. No Claude Design output exists yet.

**Product:** Permit Status Query Agent – internal tool for county permit office staff.
**Tagline:** Ask questions about building permit applications in natural language.
**Audience:** Non-technical government staff; demo audience of managers. Tone: calm, trustworthy, professional, plain language.

## Screen (single page, desktop-first, responsive)
1. **Header:** product name + tagline; subtle county/seal placeholder.
2. **Left sidebar:** "Database information" card (record count, "Read-only" badge); "Example questions" – 10 clickable chips/buttons.
3. **Main column – conversation:** user question bubble; assistant card containing
   - **Answer** (plain English, 1–4 sentences, largest text)
   - **SQL query** (monospace code block with copy button, collapsed-by-default option)
   - **Results table** (sticky header, zebra rows, status shown as colour-coded pills: Pending amber, Approved green, Rejected red, Under Review blue; row count; "first 100 rows" notice)
4. **Question input:** fixed at the bottom, large, placeholder "Ask a question about permits…".
5. **States:** loading ("Asking the agent…"), empty results ("No matching records were found"), and friendly errors for: missing API key (with setup steps), database cannot be opened, SQL rejected (read-only explanation), MCP connection failed, AI request failed.

## Style
- Palette: deep navy + slate neutrals, one teal accent; WCAG AA contrast; status colours must also have text labels (not colour-only).
- Typography: clean sans-serif; monospace for SQL.
- Spacing generous; cards with light borders, no heavy shadows; no decorative imagery.
- Accessibility: keyboard navigable, visible focus, screen-reader labels for table and status pills.

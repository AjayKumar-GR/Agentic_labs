"""Creates the demo assets: two FICTIONAL agency templates and sample workflows.

Run once (already done for you):   python scripts/build_samples.py

Everything here is made up for demonstration. No real agency name, logo or
policy is used.
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "templates" / "approved_templates"
SAMPLES = ROOT / "data" / "sample_workflows"

# ----------------------------------------------------------------------
# Sample workflow text (fictional)
# ----------------------------------------------------------------------
RENEWAL_TEXT = """Online Vehicle Registration Renewal - Tested Workflow
Version: Test Cycle 3 (FICTIONAL SAMPLE - State Department of Motor Services)

Purpose:
Help a customer at the service counter renew a vehicle registration using the online renewal system.

Audience:
Counter staff at Service Centers

Prerequisites:
- You are logged in to the Counter Services Portal.
- The customer has the renewal notice or the license plate number.
- The customer has a credit or debit card for payment.

Step 1: Open the Online Renewal application.
Screen: The Counter Services Portal home page shows a tile named "Vehicle Renewal".
Note: Use only the Chrome or Edge browser.

Step 2: Select "Start Renewal", then choose "Assisted Renewal".
Screen: Two buttons appear: "Self Service" and "Assisted Renewal".
Warning: Do not choose "Self Service". The session times out after 2 minutes.

Step 3: Enter the customer's license plate number and the last 4 digits of the VIN.
Required input: License plate number; last 4 digits of the VIN.
Note: Plate numbers contain no spaces.

Step 4: Review the vehicle details shown on the screen with the customer.
Screen: A summary panel lists make, model, year and plate number.
Decision: If the details do not match the customer's vehicle, select "Cancel" and send the customer to the Title and Records desk.

Step 5: Check the eligibility status.
Screen: A green banner reads "Eligible" or a red banner reads "Not Eligible" with a reason code.
Decision: If the banner is red, write down the reason code and do not continue the renewal.
Warning: Never override a "Not Eligible" status.

Step 6: Confirm the customer's mailing address.
Required input: Confirm the address on screen or type the corrected address.
Note: The registration sticker is mailed to this address.

Step 7: Select the registration period.
Screen: Radio buttons show "1 Year" and "2 Years".
Decision: Ask the customer which period they want.

Step 8: Review the fee summary with the customer.
Screen: A fee table lists each charge and a total.
Note: Read the fees from the screen. Do not quote fees from memory.

Step 9: Take the customer's payment.
Required input: Card number, expiration date and security code entered by the customer on the card reader.
Warning: Do not write down or store the card number.

Step 10: Select "Submit Renewal" and confirm.
Screen: A confirmation page shows a confirmation number.

Step 11: Print the receipt and the temporary registration and give both to the customer.
Note: Tell the customer the sticker arrives by mail.

Step 12: Select "End Session" to close the renewal.
Warning: Always select "End Session" so the customer's data is cleared from the screen.

Troubleshooting:
- Page does not load: Refresh the page once. If it still does not load, tell your supervisor.
- Plate number not found: Check each character with the customer and enter it again.
- Payment declined: Ask the customer for a different payment method.

Tips:
- Keep the renewal notice in view while entering the plate number.
"""

STICKER_TEXT = """Replace a Lost Registration Sticker - Tested Workflow (FICTIONAL SAMPLE)

1. Open the Counter Services Portal and select the "Sticker Replacement" tile.
2. Search for the customer's record using the license plate number.
   Note: Plate numbers contain no spaces.
3) Ask the customer to show photo identification.
   Warning: Do not continue without photo identification.
4. Confirm the mailing address on file.
   Decision: If the address is out of date, update it before continuing.
5. Select "Order Replacement Sticker" and confirm the fee shown on screen.
6. Give the customer the confirmation number printed on the receipt.
"""

ADDRESS_ROWS = [
    ("Step", "Action", "Screen", "Notes", "Warnings"),
    ("1", "Open the Customer Records application.", "Home page with a search box.", "Use Chrome or Edge.", ""),
    ("2", "Search by driver license number.", "Results list shows name and date of birth.", "Enter the number without dashes.", ""),
    ("3", "Select the customer's record and choose Update Address.", "Address form opens.", "", "Do not edit the name on this form."),
    ("4", "Enter the new mailing address and select Save.", "A green 'Saved' message appears.", "The new address applies to all future mailings.", ""),
]


def parse_text_for_pdf(text: str):
    return text.splitlines()


# ----------------------------------------------------------------------
# Logo (fictional)
# ----------------------------------------------------------------------
def make_logo(initials: str, color: str) -> bytes:
    img = Image.new("RGBA", (240, 240), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((6, 6, 234, 234), fill=color)
    d.ellipse((26, 26, 214, 214), outline="white", width=6)
    try:
        font = ImageFont.truetype("arialbd.ttf", 78)
    except OSError:
        font = ImageFont.load_default()
    w = d.textlength(initials, font=font)
    d.text(((240 - w) / 2, 80), initials, fill="white", font=font)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def add_page_number(paragraph):
    run = paragraph.add_run()
    for kind, text in (("begin", None), (None, "PAGE"), ("end", None)):
        if kind:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), kind)
        else:
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = text
        run._r.append(el)


def style_doc(doc, color: str, font: str):
    rgb = RGBColor.from_string(color)
    doc.styles["Normal"].font.name = font
    doc.styles["Normal"].font.size = Pt(11)
    for name, size in (("Title", 26), ("Heading 1", 16), ("Heading 2", 13)):
        st = doc.styles[name]
        st.font.name = font
        st.font.size = Pt(size)
        st.font.bold = True
        st.font.color.rgb = rgb
    sec = doc.sections[0]
    sec.left_margin = sec.right_margin = Inches(0.9)


def shade(cell, hex_fill: str):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    tcPr.append(shd)


# ----------------------------------------------------------------------
# Template 1: placeholder-based (fully marked up)
# ----------------------------------------------------------------------
def build_template_motor():
    color = "1F3864"
    doc = Document()
    style_doc(doc, color, "Calibri")
    cp = doc.core_properties
    cp.title = "Motor Services Job Aid Template (Fictional)"
    cp.author = "State Department of Motor Services (FICTIONAL SAMPLE)"
    cp.keywords = "FICTIONAL, demo, job aid"
    cp.comments = "Fictional demonstration template with {{PLACEHOLDER}} fields. Not an official agency document."

    sec = doc.sections[0]
    hp = sec.header.paragraphs[0]
    hp.add_run().add_picture(io.BytesIO(make_logo("SDMS", "#" + color)), width=Inches(0.6))
    r = hp.add_run("   State Department of Motor Services (FICTIONAL SAMPLE)")
    r.bold = True
    r.font.color.rgb = RGBColor.from_string(color)
    fp = sec.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fp.add_run("FICTIONAL SAMPLE - for training demonstration only  |  Page ").font.size = Pt(9)
    add_page_number(fp)

    doc.add_paragraph("{{TITLE}}", style="Title")
    t = doc.add_table(rows=3, cols=2)
    t.style = "Table Grid"
    for i, (k, v) in enumerate((("Document type", "{{DOC_TYPE}}"), ("Date", "{{DATE}}"), ("Source workflow", "{{SOURCE_NAME}}"))):
        t.cell(i, 0).text = k
        t.cell(i, 0).paragraphs[0].runs[0].bold = True
        shade(t.cell(i, 0), "D9E2F3")
        t.cell(i, 1).text = v
    doc.add_paragraph()
    for heading, key in (("Purpose", "PURPOSE"), ("Intended Audience", "AUDIENCE"), ("Before You Begin", "PREREQUISITES"),
                         ("Step-by-Step Procedure", "STEPS"), ("Important Notes and Warnings", "NOTES_WARNINGS"),
                         ("Troubleshooting", "TROUBLESHOOTING"), ("Tips", "TIPS"), ("Gaps in the Source Workflow", "MISSING_INFO")):
        doc.add_heading(heading, level=1)
        doc.add_paragraph("{{%s}}" % key)
    doc.save(TEMPLATES / "Motor_Services_Job_Aid_Template_FICTIONAL.docx")


# ----------------------------------------------------------------------
# Template 2: heading-based (no block placeholders; guidance text in brackets)
# ----------------------------------------------------------------------
def build_template_county():
    color = "1E6B52"
    doc = Document()
    style_doc(doc, color, "Georgia")
    cp = doc.core_properties
    cp.title = "County Service Bureau Standard Guide (Fictional)"
    cp.author = "Riverbend County Service Bureau (FICTIONAL SAMPLE)"
    cp.keywords = "FICTIONAL, demo, standard guide"
    cp.comments = "Fictional demonstration template that uses headings only. Not an official agency document."

    sec = doc.sections[0]
    hp = sec.header.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    hp.add_run("Riverbend County Service Bureau (FICTIONAL SAMPLE)   ").italic = True
    hp.add_run().add_picture(io.BytesIO(make_logo("RCSB", "#" + color)), width=Inches(0.55))
    fp = sec.footer.paragraphs[0]
    fp.add_run("Internal training use - fictional demonstration  |  Page ").font.size = Pt(9)
    add_page_number(fp)

    band = doc.add_table(rows=1, cols=1)
    band.style = "Table Grid"
    band.cell(0, 0).text = "STANDARD OPERATING GUIDE"
    shade(band.cell(0, 0), "E2F0EA")
    band.cell(0, 0).paragraphs[0].runs[0].bold = True
    doc.add_paragraph("{{TITLE}}", style="Title")
    doc.add_paragraph("Prepared for county service counter staff  -  {{DATE}}")

    for heading, hint in (("1. Overview", "[Describe the purpose of this guide.]"),
                          ("2. Who Should Use This Guide", "[Name the staff roles this guide is for.]"),
                          ("3. What You Need First", "[List what must be ready before starting.]"),
                          ("4. Procedure", "[Insert the numbered steps here.]"),
                          ("5. Cautions", "[Summarize the warnings and notes.]"),
                          ("6. Common Problems", "[List common problems and fixes.]")):
        doc.add_heading(heading, level=1)
        doc.add_paragraph(hint)
    doc.save(TEMPLATES / "County_Service_Bureau_Standard_Guide_FICTIONAL.docx")


# ----------------------------------------------------------------------
# Sample workflows
# ----------------------------------------------------------------------
def build_sample_docs():
    SAMPLES.mkdir(parents=True, exist_ok=True)
    (SAMPLES / "vehicle_renewal_workflow.txt").write_text(RENEWAL_TEXT, encoding="utf-8")
    (SAMPLES / "lost_sticker_workflow.txt").write_text(STICKER_TEXT, encoding="utf-8")

    # DOCX version of the renewal workflow (headings + paragraphs)
    doc = Document()
    lines = RENEWAL_TEXT.splitlines()
    doc.add_heading(lines[0], 0)
    for line in lines[1:]:
        if not line.strip():
            continue
        if line.endswith(":") and line[:-1] in ("Purpose", "Audience", "Prerequisites", "Troubleshooting", "Tips"):
            doc.add_heading(line[:-1] + ":", 2)
        elif line.startswith("- "):
            doc.add_paragraph(line[2:], style="List Bullet")
        elif line.startswith("Step "):
            doc.add_paragraph().add_run(line).bold = True
        else:
            doc.add_paragraph(line)
    doc.save(SAMPLES / "vehicle_renewal_workflow.docx")

    # Table-based DOCX (Step | Action | Screen | Notes | Warnings)
    doc = Document()
    doc.add_heading("Update Customer Address - Tested Workflow (FICTIONAL SAMPLE)", 0)
    tbl = doc.add_table(rows=len(ADDRESS_ROWS), cols=5)
    tbl.style = "Table Grid"
    for i, row in enumerate(ADDRESS_ROWS):
        for j, val in enumerate(row):
            tbl.cell(i, j).text = val
    doc.save(SAMPLES / "address_change_table_workflow.docx")

    # PDF version of the renewal workflow
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
    from xml.sax.saxutils import escape

    styles = getSampleStyleSheet()
    flow = [Paragraph(escape(lines[0]), styles["Title"])]
    for line in lines[1:]:
        if not line.strip():
            flow.append(Spacer(1, 4))
            continue
        flow.append(Paragraph(escape(line), styles["Heading3"] if line.startswith("Step ") else styles["BodyText"]))
    SimpleDocTemplate(str(SAMPLES / "vehicle_renewal_workflow.pdf"), pagesize=letter).build(flow)


if __name__ == "__main__":
    TEMPLATES.mkdir(parents=True, exist_ok=True)
    build_template_motor()
    build_template_county()
    build_sample_docs()
    print("Created templates in", TEMPLATES)
    print("Created sample workflows in", SAMPLES)
    sys.exit(0)

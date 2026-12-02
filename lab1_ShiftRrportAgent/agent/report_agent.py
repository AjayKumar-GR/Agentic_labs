import os
import json
from datetime import datetime
from pathlib import Path

import anthropic
from dotenv import load_dotenv


# Load environment variables from .env
load_dotenv()

# Create the Claude API client
client = anthropic.Anthropic(
    api_key=os.getenv("ANTHROPIC_API_KEY")
)

# Read agent instructions
INSTRUCTIONS_PATH = (
    Path(__file__).parent / "instructions.md"
)


def load_agent_instructions():
    """
    Read the instructions that define the agent's behavior.
    """

    with open(
        INSTRUCTIONS_PATH,
        "r",
        encoding="utf-8"
    ) as file:

        return file.read()


def _object(**properties):
    """
    A JSON schema object in which every property is required.
    """

    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _array(items):
    return {"type": "array", "items": items}


def _choice(*values):
    return {"type": "string", "enum": list(values)}


STRING = {"type": "string"}
INTEGER = {"type": "integer"}

# What counts as an anomaly, and how each limit is shown to the reader
LIMITS = {
    "High Downtime": "30 min or more",
    "High Defect Count": "10 defects or more",
    "Low Production": "under 250 units",
}
ANOMALY_UNITS = {
    "High Downtime": "min",
    "High Defect Count": "defects",
    "Low Production": "units",
}

STATUSES = ("On target", "Needs attention", "Critical")
RATINGS = ("Strong", "Acceptable", "Weak")
PRIORITIES = ("High", "Medium", "Low")

# Shape of the agent's reply. The agent fills it in this order:
# file check, metrics, comparison, anomalies, narrative.
# The report itself is built from these fields by render_report(), so its
# layout is the same every time. The agent only writes the short texts.
ANOMALY_SCHEMA = _object(
    shift=STRING,
    type=_choice(*LIMITS),
    line=STRING,
    machine=STRING,
    value=INTEGER,
)

LINE_SCHEMA = _object(
    line=STRING,
    units_produced=INTEGER,
    downtime_minutes=INTEGER,
    defects=INTEGER,
    machine_count=INTEGER,
)

METRICS_SCHEMA = _object(
    total_production=INTEGER,
    total_downtime=INTEGER,
    total_defects=INTEGER,
    machine_count=INTEGER,
    line_count=INTEGER,
    line_metrics=_array(LINE_SCHEMA),
)

CHANGE_SCHEMA = _object(
    current=INTEGER,
    previous=INTEGER,
    difference=INTEGER,
    # null when the previous value is 0
    percentage_change={"anyOf": [{"type": "number"}, {"type": "null"}]},
)

# One entry per shift (rows sharing shift_date and shift_name), oldest first
SHIFT_SCHEMA = _object(
    shift_date=STRING,
    shift_name=STRING,
    files=_array(STRING),
    metrics=METRICS_SCHEMA,
)

# The newest shift against the one before it; null with a single shift
COMPARISON_SCHEMA = _object(
    current_shift=STRING,
    previous_shift=STRING,
    total_production=CHANGE_SCHEMA,
    total_downtime=CHANGE_SCHEMA,
    total_defects=CHANGE_SCHEMA,
)

# The only free text in the report, in fixed slots
NARRATIVE_SCHEMA = _object(
    status=_choice(*STATUSES),
    executive_summary=STRING,
    key_findings=_array(STRING),
    trend=STRING,
    line_assessments=_array(_object(
        line=STRING,
        rating=_choice(*RATINGS),
        comment=STRING,
    )),
    recommended_actions=_array(_object(
        priority=_choice(*PRIORITIES),
        action=STRING,
        reason=STRING,
    )),
    conclusion=STRING,
)

RESPONSE_SCHEMA = _object(
    file_errors=_array(STRING),
    shifts=_array(SHIFT_SCHEMA),
    comparison={"anyOf": [COMPARISON_SCHEMA, {"type": "null"}]},
    anomalies=_array(ANOMALY_SCHEMA),
    narrative=NARRATIVE_SCHEMA,
)


# --------------------------------------------------
# Report layout (the same sections, tables and order every time)
# --------------------------------------------------

def shift_label(shift):
    return f"{shift['shift_date']} {shift['shift_name']}"


def _num(value):
    return f"{value:,}"


def _signed(value):
    return f"{value:+,}"


def _percent(value):
    return "n/a" if value is None else f"{value:+.1f}%"


def _cell(value):
    return str(value).replace("|", "\\|").replace("\n", " ").strip()


def _table(headers, rows, right=()):
    """
    A Markdown table; columns listed in `right` are right-aligned.
    """

    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(
            "---:" if i in right else "---" for i in range(len(headers))
        ) + " |",
    ]

    for row in rows:
        lines.append("| " + " | ".join(_cell(c) for c in row) + " |")

    return lines


def _by_priority(actions):
    order = {name: i for i, name in enumerate(PRIORITIES)}

    return sorted(actions, key=lambda a: order[a["priority"]])


def render_report(result, generated=None):
    """
    Build the Markdown report from a valid agent result. Every report has
    the same title, sections, tables and order; only the numbers and the
    short texts from the agent change.
    """

    shifts = result["shifts"]
    current = shifts[-1]
    metrics = current["metrics"]
    comparison = result["comparison"]
    narrative = result["narrative"]
    multiple = len(shifts) > 1
    files = sorted({name for s in shifts for name in s["files"]})
    generated = generated or datetime.now()

    out = ["# Production Shift Report", ""]

    out += [
        f"- **Current shift:** {shift_label(current)}",
        "- **Compared with:** "
        + (comparison["previous_shift"] if comparison else "not applicable (one shift)"),
        f"- **Shifts covered:** {len(shifts)}",
        f"- **Files:** {', '.join(files)}",
        f"- **Overall status:** {narrative['status']}",
        f"- **Generated:** {generated:%Y-%m-%d %H:%M}",
        "",
    ]

    # 1. Executive summary
    out += ["## 1. Executive Summary", "", narrative["executive_summary"], ""]
    if narrative["key_findings"]:
        out += ["**Key findings**", ""]
        out += [f"- {finding}" for finding in narrative["key_findings"]]
        out += [""]

    # 2. KPI summary
    out += ["## 2. Production KPI Summary", ""]
    if comparison:
        previous = shifts[-2]["metrics"]
        rows = []
        for label, key, field in (
            ("Units produced", "total_production", "total_production"),
            ("Downtime (min)", "total_downtime", "total_downtime"),
            ("Defects", "total_defects", "total_defects"),
        ):
            change = comparison[field]
            rows.append([
                label,
                _num(change["current"]),
                _num(change["previous"]),
                _signed(change["difference"]),
                _percent(change["percentage_change"]),
            ])
        for label, key in (
            ("Machines", "machine_count"),
            ("Production lines", "line_count"),
        ):
            rows.append([
                label,
                _num(metrics[key]),
                _num(previous[key]),
                _signed(metrics[key] - previous[key]),
                "",
            ])
        out += _table(
            ["Metric", "Current", "Previous", "Change", "% change"],
            rows,
            right=(1, 2, 3, 4),
        )
    else:
        out += _table(
            ["Metric", "Value"],
            [
                ["Units produced", _num(metrics["total_production"])],
                ["Downtime (min)", _num(metrics["total_downtime"])],
                ["Defects", _num(metrics["total_defects"])],
                ["Machines", _num(metrics["machine_count"])],
                ["Production lines", _num(metrics["line_count"])],
            ],
            right=(1,),
        )
    out += [""]

    # 3. Shift comparison and trend
    out += ["## 3. Shift Comparison and Trend", ""]
    if multiple:
        out += _table(
            ["Shift", "Units", "Downtime (min)", "Defects", "Machines", "Lines"],
            [
                [
                    shift_label(s),
                    _num(s["metrics"]["total_production"]),
                    _num(s["metrics"]["total_downtime"]),
                    _num(s["metrics"]["total_defects"]),
                    _num(s["metrics"]["machine_count"]),
                    _num(s["metrics"]["line_count"]),
                ]
                for s in shifts
            ],
            right=(1, 2, 3, 4, 5),
        )
        out += ["", narrative["trend"], ""]
    else:
        out += [
            "Only one shift was provided, so there is no earlier shift "
            "to compare with.",
            "",
        ]

    # 4. Production line performance
    out += ["## 4. Production Line Performance", ""]
    assessment = {a["line"]: a for a in narrative["line_assessments"]}
    rows = []
    for line in metrics["line_metrics"]:
        found = assessment.get(line["line"], {})
        rows.append([
            line["line"],
            _num(line["units_produced"]),
            _num(line["downtime_minutes"]),
            _num(line["defects"]),
            _num(line["machine_count"]),
            found.get("rating", ""),
            found.get("comment", ""),
        ])
    out += _table(
        ["Line", "Units", "Downtime (min)", "Defects", "Machines",
         "Rating", "Assessment"],
        rows,
        right=(1, 2, 3, 4),
    )
    out += [""]

    # 5. Anomalies
    out += ["## 5. Anomalies and Operational Concerns", ""]
    if result["anomalies"]:
        out += _table(
            ["Shift", "Line", "Machine", "Type", "Value", "Limit"],
            [
                [
                    a["shift"],
                    a["line"],
                    a["machine"],
                    a["type"],
                    f"{_num(a['value'])} {ANOMALY_UNITS[a['type']]}",
                    LIMITS[a["type"]],
                ]
                for a in result["anomalies"]
            ],
            right=(4,),
        )
    else:
        out += ["No anomalies were detected."]
    out += [""]

    # 6. Recommended actions
    out += ["## 6. Recommended Actions", ""]
    if narrative["recommended_actions"]:
        out += _table(
            ["Priority", "Action", "Why"],
            [
                [a["priority"], a["action"], a["reason"]]
                for a in _by_priority(narrative["recommended_actions"])
            ],
        )
    else:
        out += ["No actions are recommended."]
    out += [""]

    # 7. Conclusion
    out += ["## 7. Conclusion", "", narrative["conclusion"], ""]

    return "\n".join(out)


def _clean_name(name):
    """
    A file name that cannot break out of its tag.
    """

    return "".join(c for c in str(name) if c not in '<>"\n\r') or "file.csv"


def generate_shift_report(files):
    """
    Give the agent one or more shift files as text: a list of
    (file_name, csv_text) pairs. It reads and checks them, groups the rows
    into shifts, calculates the metrics, compares the newest shift with the
    one before it (when there is one), detects anomalies and writes the
    short texts of the report.

    Returns a dict shaped like RESPONSE_SCHEMA, plus "report": the Markdown
    report built by render_report(). If "file_errors" is not empty, the
    files were rejected and the other values are blank.
    """

    files = list(files)
    if not files:
        raise ValueError("Provide at least one shift file.")

    # Load the agent's behavioral instructions
    instructions = load_agent_instructions()

    file_blocks = "\n\n".join(
        f'<shift_file name="{_clean_name(name)}">\n{text}\n</shift_file>'
        for name, text in files
    )
    count = "the shift file" if len(files) == 1 else f"the {len(files)} shift files"

    # Ask Claude to do the whole job from the raw file contents
    response = client.messages.create(
        model=os.getenv("ANTHROPIC_MODEL"),
        max_tokens=16000,  # must cover thinking, calculations and the texts
        system=instructions,
        output_config={
            "format": {"type": "json_schema", "schema": RESPONSE_SCHEMA}
        },
        messages=[
            {
                "role": "user",
                "content": (
                    f"Read and check {count} below, group the rows into "
                    "shifts, calculate the metrics, detect the anomalies, "
                    "then write the report texts according to your "
                    "instructions.\n\n"
                    f"{file_blocks}"
                )
            }
        ]
    )

    # A cut-off or refused reply would not be valid JSON
    if response.stop_reason != "end_turn":
        raise RuntimeError(
            f"The agent did not finish its reply ({response.stop_reason})."
        )

    # Extract the text response
    response_text = "".join(
        block.text
        for block in response.content
        if block.type == "text"
    )

    result = json.loads(response_text)

    if result["file_errors"]:
        result["report"] = ""
        return result

    if not result["shifts"]:
        raise RuntimeError("The agent found no shifts in the files.")

    # Show every anomaly with the limit it broke
    for anomaly in result["anomalies"]:
        anomaly["limit"] = LIMITS[anomaly["type"]]
        anomaly["unit"] = ANOMALY_UNITS[anomaly["type"]]

    result["report"] = render_report(result)

    return result

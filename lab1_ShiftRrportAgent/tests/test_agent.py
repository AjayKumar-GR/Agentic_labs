"""
Tests for the report agent.

By default these run offline with a stand-in for Claude, so they are free.
To also check Claude's real answers on the sample files (one billed call):

    $env:RUN_LIVE_TEST = "1"
    .\\.venv\\Scripts\\python.exe -m pytest
"""

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent import report_agent


SAMPLE_FOLDER = Path(__file__).resolve().parent.parent / "data" / "sample"


def sample_files(*names):
    names = names or ("previous_shift.csv", "current_shift.csv")
    return [
        (name, (SAMPLE_FOLDER / name).read_text(encoding="utf-8"))
        for name in names
    ]


# A reply that stops the pipeline early, for tests that only look at the request
REJECTED = json.dumps({"file_errors": ["stand-in reply"]})


def use_fake_claude(monkeypatch, stop_reason, text):
    """
    Replace the API call. Returns a dict that records what was sent.
    """

    sent = {}

    def create(**kwargs):
        sent.update(kwargs)
        return SimpleNamespace(
            stop_reason=stop_reason,
            content=[SimpleNamespace(type="text", text=text)],
        )

    monkeypatch.setattr(report_agent.client.messages, "create", create)

    return sent


@pytest.mark.parametrize("count", [1, 2, 3])
def test_agent_receives_instructions_and_every_file(monkeypatch, count):

    sent = use_fake_claude(monkeypatch, "end_turn", REJECTED)
    files = sample_files(
        "older_shift.csv", "previous_shift.csv", "current_shift.csv"
    )[-count:]

    report_agent.generate_shift_report(files)

    message = sent["messages"][0]["content"]

    assert sent["system"] == report_agent.load_agent_instructions()
    for name, text in files:
        assert f'<shift_file name="{name}">' in message
        assert text in message


def test_file_names_cannot_break_the_tag(monkeypatch):

    sent = use_fake_claude(monkeypatch, "end_turn", REJECTED)

    report_agent.generate_shift_report([('x">evil<', "a")])

    assert '<shift_file name="xevil">' in sent["messages"][0]["content"]


def test_no_files_is_rejected():

    with pytest.raises(ValueError):
        report_agent.generate_shift_report([])


def test_agent_reply_is_returned(monkeypatch):

    reply = {"file_errors": ["current.csv row 2: units_produced is empty."]}
    use_fake_claude(monkeypatch, "end_turn", json.dumps(reply))

    result = report_agent.generate_shift_report([("a.csv", "a")])

    assert result == {**reply, "report": ""}


def metrics(units, downtime, defects, lines):
    return {
        "total_production": units,
        "total_downtime": downtime,
        "total_defects": defects,
        "machine_count": sum(l["machine_count"] for l in lines),
        "line_count": len(lines),
        "line_metrics": lines,
    }


def change(current, previous):
    return {
        "current": current,
        "previous": previous,
        "difference": current - previous,
        "percentage_change": round((current - previous) / previous * 100, 2),
    }


LINES = [
    {"line": "Line 1", "units_produced": 800, "downtime_minutes": 35,
     "defects": 13, "machine_count": 2},
    {"line": "Line 2", "units_produced": 210, "downtime_minutes": 45,
     "defects": 15, "machine_count": 1},
]

NARRATIVE = {
    "status": "Critical",
    "executive_summary": "Production was 1010 units.",
    "key_findings": ["CNC-03 logged 45 minutes of downtime."],
    "trend": "Production fell.",
    "line_assessments": [
        {"line": "Line 1", "rating": "Acceptable", "comment": "Within limits."},
        {"line": "Line 2", "rating": "Weak", "comment": "CNC-03 was flagged."},
    ],
    "recommended_actions": [
        {"priority": "Low", "action": "Monitor Line 1.", "reason": "Rising."},
        {"priority": "High", "action": "Inspect CNC-03.", "reason": "45 min."},
    ],
    "conclusion": "Investigate CNC-03.",
}


def make_result(shift_count):
    shifts = [
        {"shift_date": f"2026-11-2{i}", "shift_name": "Shift A",
         "files": [f"day{i}.csv"], "metrics": metrics(1100 - i * 50, 40, 10, LINES)}
        for i in range(shift_count)
    ]
    comparison = None
    if shift_count > 1:
        comparison = {
            "current_shift": "2026-11-2%d Shift A" % (shift_count - 1),
            "previous_shift": "2026-11-2%d Shift A" % (shift_count - 2),
            "total_production": change(1000, 1050),
            "total_downtime": change(94, 50),
            "total_defects": change(36, 13),
        }
    return {
        "file_errors": [],
        "shifts": shifts,
        "comparison": comparison,
        "anomalies": [{"shift": shifts[-1]["shift_date"] + " Shift A",
                       "type": "High Downtime", "line": "Line 2",
                       "machine": "CNC-03", "value": 45}],
        "narrative": NARRATIVE,
    }


def headings(markdown):
    return [l for l in markdown.splitlines() if l.startswith("#")]


@pytest.mark.parametrize("count", [1, 2, 3])
def test_report_layout_is_the_same_for_any_number_of_shifts(count):

    report = report_agent.render_report(make_result(count))

    assert headings(report) == [
        "# Production Shift Report",
        "## 1. Executive Summary",
        "## 2. Production KPI Summary",
        "## 3. Shift Comparison and Trend",
        "## 4. Production Line Performance",
        "## 5. Anomalies and Operational Concerns",
        "## 6. Recommended Actions",
        "## 7. Conclusion",
    ]


def test_report_has_tables_and_orders_actions_by_priority():

    report = report_agent.render_report(make_result(2))

    assert "| Metric | Current | Previous | Change | % change |" in report
    assert "| Units produced | 1,000 | 1,050 | -50 | -4.8% |" in report
    assert "| CNC-03 | High Downtime | 45 min | 30 min or more |" in report
    assert report.index("Inspect CNC-03.") < report.index("Monitor Line 1.")


def test_report_without_comparison_says_so():

    report = report_agent.render_report(make_result(1))

    assert "Only one shift was provided" in report
    assert "| Metric | Value |" in report


def test_schema_fixes_the_choices_the_agent_can_make():

    narrative = report_agent.RESPONSE_SCHEMA["properties"]["narrative"]
    properties = narrative["properties"]

    assert properties["status"]["enum"] == list(report_agent.STATUSES)
    assert "report" not in report_agent.RESPONSE_SCHEMA["properties"]
    assert properties["line_assessments"]["items"]["properties"][
        "rating"]["enum"] == list(report_agent.RATINGS)
    assert properties["recommended_actions"]["items"]["properties"][
        "priority"]["enum"] == list(report_agent.PRIORITIES)


@pytest.mark.parametrize("stop_reason", ["max_tokens", "refusal"])
def test_unfinished_reply_is_rejected(monkeypatch, stop_reason):

    use_fake_claude(monkeypatch, stop_reason, "")

    with pytest.raises(RuntimeError):
        report_agent.generate_shift_report([("a.csv", "a")])


@pytest.mark.skipif(
    os.getenv("RUN_LIVE_TEST") != "1",
    reason="set RUN_LIVE_TEST=1 to call Claude (billed)",
)
def test_claude_answers_on_sample_files():

    result = report_agent.generate_shift_report(sample_files())

    assert result["file_errors"] == []

    # (current, previous, percentage change)
    expected_totals = {
        "total_production": (1240, 1350, -8.15),
        "total_downtime": (94, 50, 88.0),
        "total_defects": (36, 13, 176.92),
    }

    previous_shift, current_shift = result["shifts"]
    assert result["comparison"]["current_shift"] == "2026-11-23 Shift B"
    assert result["comparison"]["previous_shift"] == "2026-11-22 Shift A"

    for name, (current, previous, change) in expected_totals.items():
        assert current_shift["metrics"][name] == current
        assert previous_shift["metrics"][name] == previous
        comparison = result["comparison"][name]
        assert comparison["percentage_change"] == (
            pytest.approx(change, abs=0.01)
        )

    found = sorted(
        (item["machine"], item["type"], item["value"])
        for item in result["anomalies"]
        if item["shift"] == "2026-11-23 Shift B"
    )

    assert found == [
        ("CNC-03", "High Defect Count", 15),
        ("CNC-03", "High Downtime", 45),
        ("CNC-03", "Low Production", 210),
        ("CNC-04", "Low Production", 230),
    ]

    assert result["report"].startswith("# Production Shift Report")
    assert result["narrative"]["status"] in report_agent.STATUSES

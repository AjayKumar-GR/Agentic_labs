import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.template_manager import list_approved_templates   # noqa: E402
from core.workflow_extractor import extract_workflow_from_path  # noqa: E402

SAMPLES = ROOT / "data" / "sample_workflows"


@pytest.fixture(scope="session")
def renewal_wf():
    return extract_workflow_from_path(SAMPLES / "vehicle_renewal_workflow.txt")


@pytest.fixture(scope="session")
def templates():
    return {t.name: t for t in list_approved_templates()}


@pytest.fixture(params=["Motor Services Job Aid Template (Fictional)",
                        "County Service Bureau Standard Guide (Fictional)"])
def template(request, templates):
    return templates[request.param]

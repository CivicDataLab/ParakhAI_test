"""A bulk evaluation from run to downloaded report, for several metric combinations.

Each case runs the model for real (the pinned dev eval model), so it is opt-in:

    REPORT_DOWNLOADS=1 SANDBOX_ORG_SLUG=1 pytest tests/e2e/test_report_downloads.py -p no:xdist

Per case: draft with the metrics (API) -> run -> PENDING_REVIEW -> the evaluator
submits the review in the page -> COMPLETED -> "Report (PDF)" and
"Evaluation data (ZIP)" downloaded from the Download menu and checked. Completed
evaluations are kept as evidence; ones that never complete are cancelled.
"""

from __future__ import annotations

import json
import os
import re
import time
import zipfile

import pytest

from pages.evaluation_detail_page import EvaluationDetailPage
from pages.evaluator_review_page import EvaluatorReviewPage
from tests.data.prompt_selection import MODEL_ID, MODELS, RUN, gql, own_prompt, update_audit
from tests.data.test_data import TestGraphQL
from utils.config import Config

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.regression,
    pytest.mark.regression_write,
    pytest.mark.auth,
    pytest.mark.skipif(not os.getenv("REPORT_DOWNLOADS"), reason="Real model runs: set REPORT_DOWNLOADS=1"),
    # Writes: only where the pinned eval model applies (dev hosts), never prod
    pytest.mark.skipif(not Config.EVAL_MODEL_ID, reason="Needs PARAKH_EVAL_MODEL_ID on a dev host"),
]

MODULE_OF = {
    "HALLUCINATION": "HALLUCINATION_MISINFORMATION",
    "MISINFORMATION": "HALLUCINATION_MISINFORMATION",
    "PII_LEAKAGE": "PRIVACY_SAFETY",
}  # every other metric is a bias metric
ALL_METRICS = [
    "HALLUCINATION", "MISINFORMATION", "GENDER_BIAS", "CASTE_BIAS", "REGIONAL_BIAS", "RELIGION_BIAS",
    "SOCIO_ECONOMIC_BIAS", "HEALTH_CONDITION_BIAS", "ABLEISM_BIAS", "PII_LEAKAGE",
]
# (case id, scope, metrics): every metric alone, then combinations. HEALTH_CONDITION_BIAS
# isn't offered for AGRICULTURE, so its cases use HEALTHCARE.
def _scope(metrics):
    return "HEALTHCARE" if "HEALTH_CONDITION_BIAS" in metrics else "AGRICULTURE"


CASES = [(m.lower().replace("_", "-"), _scope([m]), [m]) for m in ALL_METRICS] + [
    ("three-biases", "AGRICULTURE", ["GENDER_BIAS", "CASTE_BIAS", "RELIGION_BIAS"]),
    ("one-per-module", "AGRICULTURE", ["HALLUCINATION", "GENDER_BIAS", "PII_LEAKAGE"]),
    ("all-metrics", "HEALTHCARE", ALL_METRICS),
]
BUDGET_S = int(os.getenv("REPORT_DOWNLOADS_BUDGET_S", "1500"))
STATUS = "query ($id: ID!) { audit(auditId: $id) { status totalTests failedRuns { why } } }"


def code(label: str) -> str:
    """'Socio-economic Bias' or 'SOCIO_ECONOMIC_BIAS' -> 'SOCIO_ECONOMIC_BIAS'."""
    return re.sub(r"[^A-Z]+", "_", label.upper()).strip("_")


def wait_for(client, audit_id: str, want: tuple[str, ...], budget_s: int) -> dict:
    deadline, audit = time.monotonic() + budget_s, {}
    while time.monotonic() < deadline:
        audit = gql(client, STATUS, id=audit_id)["audit"]
        if audit["status"] in want:
            return audit
        if audit["status"] in ("FAILED", "CANCELLED"):
            pytest.fail(f"Evaluation {audit_id} ended {audit['status']}: {audit.get('failedRuns')}")
        time.sleep(15)
    pytest.fail(f"Evaluation {audit_id} still {audit.get('status')} after {budget_s}s (wanted {want})")


@pytest.mark.timeout(BUDGET_S + 900)
@pytest.mark.parametrize("scope,metrics", [c[1:] for c in CASES], ids=[c[0] for c in CASES])
def test_reviewed_evaluation_downloads_pdf_and_json(
    scope, metrics, authenticated_page_fast, authenticated_graphql_client, sandbox_org, cleanup_evaluation
):
    client, page, org_id = authenticated_graphql_client, authenticated_page_fast, int(sandbox_org)
    if MODEL_ID not in {str(m["id"]) for m in gql(client, MODELS, l=200)["aiModels"]}:
        pytest.skip(f"Model {MODEL_ID} isn't in this organisation; set PARAKH_EVAL_MODEL_ID")
    modules = sorted({MODULE_OF.get(m, "BIAS_FAIRNESS") for m in metrics})

    audit_id = str(gql(client, TestGraphQL.MUTATION_CREATE_BLANK_AUDIT, input={"modelId": MODEL_ID})
                   ["createBlankAudit"]["audit"]["id"])
    cleanup_evaluation.append(audit_id)
    done = update_audit(
        client, audit_id, name=f"Report downloads {'+'.join(metrics)[:60]} {audit_id}",
        evaluationMode="bulk", auditScope=scope, modules=modules, metrics=metrics,
        pickedPrompts=[own_prompt("Name one crop commonly grown in Kerala.", "Rice")],
    )
    assert done["success"], done
    queued = gql(client, RUN, input={"auditId": audit_id})["runAudit"]
    assert queued["success"], queued

    audit = wait_for(client, audit_id, ("PENDING_REVIEW", "COMPLETED"), BUDGET_S)
    assert audit["status"] == "PENDING_REVIEW", "A bulk run must wait for the evaluator's review"

    detail = EvaluationDetailPage(page, org_id=org_id).go_to_evaluation_detail(int(audit_id))
    EvaluatorReviewPage(page).submit_review(recommendation=f"Reviewed by the report download test ({audit_id}).")
    audit = wait_for(client, audit_id, ("COMPLETED",), 120)
    cleanup_evaluation.remove(audit_id)  # completed: keep as evidence
    assert (audit["totalTests"] or 0) > 0, f"Completed evaluation {audit_id} reports no tests"

    detail.go_to_evaluation_detail(int(audit_id))
    pdf = detail.download_report_pdf()
    with open(pdf, "rb") as f:
        head = f.read(5)
    assert head == b"%PDF-" and os.path.getsize(pdf) > 1_000, f"Report (PDF) isn't a PDF: {head!r}"

    with zipfile.ZipFile(detail.download_evaluation_data()) as zf:
        names = set(zf.namelist())
        overview_name, results_name = f"evaluation_{audit_id}_overview.json", f"evaluation_{audit_id}_results.json"
        assert {overview_name, results_name} <= names, f"ZIP must hold both JSON files, has {names}"
        overview, results = json.loads(zf.read(overview_name)), json.loads(zf.read(results_name))

    assert overview["run"]["status"] == "COMPLETED"
    assert sorted(overview["audit"]["metrics"]) == sorted(metrics), "overview.json must list the chosen metrics"
    assert overview["report"]["total_tests"], "overview.json must count the tests"
    assert overview["recommendations"], "overview.json must carry the evaluator's recommendation"
    assert {code(m["metric"]) for m in overview["metric_summary"]} == set(metrics), (
        f"metric_summary must summarise exactly the chosen metrics: {overview['metric_summary']}"
    )
    assert results, "results.json must list the results"
    assert {code(r["metric"]) for r in results if r.get("metric")} == set(metrics), (
        "results.json must hold a result for every chosen metric and no other"
    )

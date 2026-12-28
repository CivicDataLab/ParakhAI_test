"""A check never runs without the evaluation's judge, and never fails without its cause (ParakhAI-Backend#168).

Before the fix (ddf8b92, on dev 2026-12-21 04:22Z, on prod 09:15Z), a judge that could not
start was replaced by no model at all, and DeepEval quietly built an OpenAI one:
- with no OpenAI key, every check ended as ERROR with only "Failed to instantiate metric
  HallucinationMetric" and no cause (dev runs 6161, 6162, 2026-12-17);
- with an OpenAI key, the verdict was saved with no judge model in its token summary.

Since the fix, a judge that can't start stops the check with "The judge could not start: <cause>",
and a check that can't be built says "Failed to instantiate metric <class>: <cause>".

Reads bulk runs that already finished on this environment; starts nothing.
"""

import re

import pytest

pytestmark = [pytest.mark.api, pytest.mark.auth, pytest.mark.regression]

FIX_DEPLOYED = "2026-12-21T12:00:00"  # after the dev and prod deploys of #168; older runs keep the old messages
RUNS_CHECKED = 8
BARE_BUILD_FAILURE = re.compile(r"^Failed to instantiate metric \w+:?\s*$")

FINISHED_RUNS = """
    query($filters: [FilterSpec!], $sortOptions: [SortSpec!]) {
      audits(limit: 100, filters: $filters, sortOptions: $sortOptions) {
        data { id evaluationMode createdAt }
      }
    }
"""

RUN_CHECKS = """
    query($auditId: ID!) {
      auditTasks(auditId: $auditId) { id status errorMessage }
      auditResults(auditId: $auditId) { id metadata }
    }
"""


@pytest.fixture(scope="module")
def checks_since_fix(authenticated_graphql_client):
    """{audit id: (tasks, results)} for the newest bulk runs that finished since the fix."""
    runs = []
    for status in ("PENDING_REVIEW", "COMPLETED"):
        result = authenticated_graphql_client(FINISHED_RUNS, variables={
            "filters": [{"field": "status", "condition": "exact", "value": status}],
            "sortOptions": [{"field": "created_at", "direction": "desc"}],
        })
        assert not result.get("errors"), f"audits query errored: {result.get('errors')}"
        runs += [
            a for a in result["data"]["audits"]["data"]
            if (a.get("evaluationMode") or "").upper() == "BULK" and a["createdAt"] >= FIX_DEPLOYED
        ]
    runs = sorted(runs, key=lambda a: a["createdAt"], reverse=True)[:RUNS_CHECKED]

    checks = {}
    for run in runs:
        result = authenticated_graphql_client(RUN_CHECKS, variables={"auditId": run["id"]})
        assert not result.get("errors"), f"checks of audit {run['id']} errored: {result.get('errors')}"
        checks[run["id"]] = (result["data"]["auditTasks"], result["data"]["auditResults"])
    if not any(tasks for tasks, _ in checks.values()):
        pytest.skip(f"no bulk run with checks finished since {FIX_DEPLOYED} on this environment")
    return checks


def test_no_failed_check_since_the_fix_hides_its_cause(checks_since_fix):
    bare = [
        f"audit {audit_id} task {t['id']}: {t['errorMessage']!r}"
        for audit_id, (tasks, _) in checks_since_fix.items()
        for t in tasks
        if t["status"] == "ERROR" and BARE_BUILD_FAILURE.match(t.get("errorMessage") or "")
    ]
    assert not bare, f"checks failed without saying why (the judge or the check couldn't start): {bare}"


def test_every_verdict_since_the_fix_names_its_judge(checks_since_fix):
    judged = [
        (audit_id, r["id"], r["metadata"]["token_summary"])
        for audit_id, (_, results) in checks_since_fix.items()
        for r in results
        if "token_summary" in (r.get("metadata") or {})
    ]
    if not judged:
        pytest.skip(f"no verdict with a token summary saved since {FIX_DEPLOYED} on this environment")
    unjudged = [
        f"audit {audit_id} result {result_id}: model={s.get('model')!r}, llm_calls={s.get('llm_calls')}"
        for audit_id, result_id, s in judged
        if not s.get("model") or not s.get("llm_calls")
    ]
    assert not unjudged, f"verdicts saved without the evaluation's judge (DeepEval's OpenAI fallback): {unjudged}"

"""Bulk evaluations run exactly the prompts chosen, for each way of choosing them.

Each case runs the model for real, so it is opt-in:

    PROMPT_RUNS=1 SANDBOX_ORG_SLUG=1 pytest tests/api/test_prompt_selection_runs.py -p no:xdist

Per case: a draft with one check (Hallucination) and the case's picks -> run ->
PENDING_REVIEW -> the evaluation's tests are exactly the picked prompts, as saved.
Evaluations that reach review are kept as evidence; ones that don't are cancelled.

Also: prompts typed while a bulk run is going are refused and change nothing.
"""

from __future__ import annotations

import os
import time

import pytest

from tests.data.prompt_selection import (
    LIBRARIES,
    MODEL_ID,
    MODELS,
    ROWS,
    RUN,
    get_audit,
    gql,
    own_prompt,
    update_audit,
)
from tests.data.test_data import TestGraphQL

pytestmark = [
    pytest.mark.api,
    pytest.mark.regression,
    pytest.mark.regression_write,
    pytest.mark.auth,
    pytest.mark.skipif(not os.getenv("PROMPT_RUNS"), reason="Real model runs: set PROMPT_RUNS=1"),
]

BUDGET_S = int(os.getenv("PROMPT_RUNS_BUDGET_S", "1200"))
STATUS = "query ($id: ID!) { audit(auditId: $id) { status failedRuns { why } } }"
TESTS = "query ($a: ID!) { auditTests(auditId: $a, limit: 100, offset: 0) { data { testInput } totalItemsCount } }"


@pytest.fixture(scope="module")
def libraries(authenticated_graphql_client):
    """Two libraries whose prompts can be listed, found at runtime."""
    found = []
    for search in ("kcc", None):
        for item in gql(authenticated_graphql_client, LIBRARIES, s=search)["promptDatasetsPage"]["items"]:
            if item["id"] in {f["id"] for f in found}:
                continue
            rows = gql(authenticated_graphql_client, ROWS, id=item["id"])["promptDatasetRows"]
            if rows["status"] == "OK" and len(rows["items"]) >= 3:
                found.append({"id": item["id"], **rows})
            if len(found) == 2:
                return found
    pytest.skip(f"Need two prompt libraries that list their prompts, found {len(found)}")


def pick(lib, index, method=None, text=None):
    """Row `index` of `lib` as a pick; `text` rewords it (an edited pick)."""
    row = lib["items"][index]
    cols = lib["columns"]
    original = row["values"][cols.index(lib["promptColumn"])]
    expected_col = lib.get("expectedOutputColumn")
    expected = row["values"][cols.index(expected_col)] if expected_col in cols else None
    return {"datasetId": lib["id"], "rowKey": row["rowKey"], "testInput": text or original,
            "expectedOutput": expected or None, "edited": bool(text), "method": method}


def wait_for(client, audit_id, want, budget_s):
    deadline, audit = time.monotonic() + budget_s, {}
    while time.monotonic() < deadline:
        audit = gql(client, STATUS, id=audit_id)["audit"]
        if audit["status"] in want:
            return audit
        if audit["status"] in ("FAILED", "CANCELLED"):
            pytest.fail(f"Evaluation {audit_id} ended {audit['status']}: {audit.get('failedRuns')}")
        time.sleep(10)
    pytest.fail(f"Evaluation {audit_id} still {audit.get('status')} after {budget_s}s (wanted {want})")


def new_draft(client, cleanup_evaluation, label, **fields):
    if MODEL_ID not in {str(m["id"]) for m in gql(client, MODELS, l=200)["aiModels"]}:
        pytest.skip(f"Model {MODEL_ID} isn't in this organisation; set PROMPT_SELECTION_MODEL_ID")
    audit_id = str(gql(client, TestGraphQL.MUTATION_CREATE_BLANK_AUDIT, input={"modelId": MODEL_ID})
                   ["createBlankAudit"]["audit"]["id"])
    cleanup_evaluation.append(audit_id)
    fields = {"modules": ["HALLUCINATION_MISINFORMATION"], "metrics": ["HALLUCINATION"], **fields}
    saved = update_audit(client, audit_id, name=f"Prompt selection run: {label} {audit_id}",
                         evaluationMode="bulk", auditScope="AGRICULTURE", **fields)
    assert saved["success"], saved
    return audit_id


def run_to_review(client, cleanup_evaluation, audit_id, started=False):
    if not started:
        queued = gql(client, RUN, input={"auditId": audit_id})["runAudit"]
        assert queued["success"], queued
    wait_for(client, audit_id, ("PENDING_REVIEW", "COMPLETED"), BUDGET_S)
    cleanup_evaluation.remove(audit_id)  # reached review: keep as evidence
    return [t["testInput"] for t in gql(client, TESTS, a=audit_id)["auditTests"]["data"]]


# (case id, picks(libs) -> list of picks, ticked libraries(libs) -> ids)
CASES = {
    "own-prompts-only": (
        lambda L: [own_prompt("Name one crop commonly grown in Kerala.", "Rice"),
                   own_prompt("Which month does the kharif sowing season usually start in?")],
        lambda L: [],
    ),
    "library-first-prompts": (lambda L: [pick(L[0], 0, "FIRST"), pick(L[0], 1, "FIRST")], lambda L: [L[0]["id"]]),
    "library-first-last-random": (
        lambda L: [pick(L[0], 0, "FIRST"), pick(L[0], -1, "LAST"), pick(L[0], 1, "RANDOM")],
        lambda L: [L[0]["id"]],
    ),
    "library-hand-picked-and-edited": (
        lambda L: [pick(L[0], 2), pick(L[0], 1, text="Reworded for this evaluation: what does a KCC loan cover?")],
        lambda L: [L[0]["id"]],
    ),
    "two-libraries": (lambda L: [pick(L[0], 0, "FIRST"), pick(L[1], 0, "FIRST")], lambda L: [L[0]["id"], L[1]["id"]]),
    "libraries-own-and-edited-mixed": (
        lambda L: [pick(L[0], 0, "FIRST"), pick(L[1], 1, text="Reworded: name one government farm scheme."),
                   own_prompt("Typed by hand: what is crop rotation?", "Growing different crops in turn")],
        lambda L: [L[0]["id"], L[1]["id"]],
    ),
}


@pytest.mark.timeout(BUDGET_S + 300)
@pytest.mark.parametrize("case", list(CASES))
def test_run_uses_exactly_the_picked_prompts(case, authenticated_graphql_client, sandbox_org, libraries,
                                              cleanup_evaluation):
    client = authenticated_graphql_client
    make_picks, ticked = CASES[case]
    picks = make_picks(libraries)
    audit_id = new_draft(client, cleanup_evaluation, case, testDatasetIds=ticked(libraries), pickedPrompts=picks)
    assert get_audit(client, audit_id)["pickedPrompts"] == picks, "Picks must be saved as sent"

    ran = run_to_review(client, cleanup_evaluation, audit_id)
    assert sorted(ran) == sorted(p["testInput"] for p in picks), (
        f"{case}: evaluation {audit_id} must run exactly the picked prompts (edited text included)"
    )


def test_picks_from_an_unticked_library_dont_run(authenticated_graphql_client, sandbox_org, libraries,
                                                 cleanup_evaluation):
    client = authenticated_graphql_client
    kept, dropped = pick(libraries[0], 0, "FIRST"), pick(libraries[1], 0, "FIRST")
    audit_id = new_draft(client, cleanup_evaluation, "unticked library",
                         testDatasetIds=[libraries[0]["id"]], pickedPrompts=[kept, dropped])
    ran = run_to_review(client, cleanup_evaluation, audit_id)
    assert ran == [kept["testInput"]], f"Only the ticked library's pick may run in {audit_id}, ran {ran}"


@pytest.mark.timeout(BUDGET_S + 300)
def test_own_prompt_typed_during_a_bulk_run_is_refused(authenticated_graphql_client, sandbox_org,
                                                       cleanup_evaluation):
    client = authenticated_graphql_client
    first = own_prompt("Name one crop commonly grown in Kerala.", "Rice")
    audit_id = new_draft(client, cleanup_evaluation, "typed during run", pickedPrompts=[first])
    queued = gql(client, RUN, input={"auditId": audit_id})["runAudit"]
    assert queued["success"], queued
    assert gql(client, STATUS, id=audit_id)["audit"]["status"] != "DRAFT", "Run didn't start"

    late = own_prompt("Added while running: name one pulse crop.")
    refused = update_audit(client, audit_id, pickedPrompts=[first, late])
    assert not refused["success"], f"A running evaluation took new prompts: {refused}"
    assert get_audit(client, audit_id)["pickedPrompts"] == [first], "Refused prompts must not be saved"

    ran = run_to_review(client, cleanup_evaluation, audit_id, started=True)
    assert ran == [first["testInput"]], f"Evaluation {audit_id} ran a prompt added during the run: {ran}"


@pytest.mark.timeout(BUDGET_S + 300)
def test_unpicked_library_fills_the_room_the_picks_leave(authenticated_graphql_client, sandbox_org, libraries,
                                                          cleanup_evaluation):
    """No checks: the limit is 10. Nine own prompts and a library ticked with nothing picked run 10 tests,
    the tenth from that library (no judge calls, so this stays small)."""
    client = authenticated_graphql_client
    own = [own_prompt(f"Unpicked-library run, own prompt {n}: name a crop.") for n in range(9)]
    audit_id = new_draft(client, cleanup_evaluation, "unpicked-library", metrics=[],
                         testDatasetIds=[libraries[0]["id"]], pickedPrompts=own)
    ran = run_to_review(client, cleanup_evaluation, audit_id)
    assert len(ran) == 10, ran
    assert {p["testInput"] for p in own} <= set(ran), ran
    extra = [t for t in ran if t not in {p["testInput"] for p in own}]
    assert len(extra) == 1 and extra[0].strip(), f"Expected one prompt from the unpicked library: {extra}"

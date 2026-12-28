"""
Prompt selection and "Edit and run again" at the API (ParakhAI-Backend#171).

#171 lets an evaluation run the prompts a person picked, from several libraries
and typed by hand, instead of a library's first ones:

- `promptDatasetRows(datasetId)` lists a library's prompts with every column,
  each with a `rowKey` the picks refer to.
- `updateAudit(pickedPrompts:)` saves the evaluation's own copy of the picks,
  on a draft only; a list it refuses saves nothing else either.
- `runAudit` refuses, with the numbers, when the picks exceed the limit
  (250 judged tests split over the chosen checks, 10 with none).
- A failed run keeps why it failed (`failedRuns`), and `reopenFailedAudit`
  turns it back into a draft under the same id.

Gated on the schema, not the merge: #171 is on dev, not on main yet.
"""

import secrets
import time
import uuid

import pytest

from tests.data.test_data import TestGraphQL, first_org_model_id

pytestmark = [pytest.mark.api, pytest.mark.regression, pytest.mark.auth]

ROWS = """
query ($id: UUID!) {
  promptDatasetRows(datasetId: $id) {
    status columns promptColumn expectedOutputColumn hasMore items { rowKey values }
  }
}
"""
LIBRARIES = "query ($s: String) { promptDatasetsPage(search: $s, limit: 40, offset: 0) { items { id } } }"
AUDIT = """
query ($id: ID!) {
  audit(auditId: $id) {
    id name status testDatasetIds
    pickedPrompts { datasetId rowKey testInput expectedOutput edited method }
    failedRuns { runNumber why whatToDo answersSaved failedAt }
  }
}
"""
UPDATE = "mutation ($input: UpdateAuditInput!) { updateAudit(input: $input) { success message } }"
RUN = "mutation ($input: RunAuditInput!) { runAudit(input: $input) { success message } }"
REOPEN = "mutation ($id: ID!) { reopenFailedAudit(auditId: $id) { success message audit { id status } } }"
AUDITS = "query ($f: [FilterSpec!]) { audits(filters: $f) { data { id } } }"


@pytest.fixture(autouse=True, scope="module")
def _requires_pr171(authenticated_graphql_client):
    r = authenticated_graphql_client('{ __type(name: "Query") { fields { name } } }')
    if "promptDatasetRows" not in {f["name"] for f in r["data"]["__type"]["fields"]}:
        pytest.skip("ParakhAI-Backend#171 not deployed here (no promptDatasetRows)")


def _gql(client, query, **variables):
    result = client(query, variables=variables or None, method="POST")
    assert not result.get("errors"), f"GraphQL errors: {result.get('errors')}"
    return result["data"]


def _audit(client, audit_id):
    return _gql(client, AUDIT, id=audit_id)["audit"]


def _update(client, audit_id, **fields):
    return _gql(client, UPDATE, input={"auditId": audit_id, **fields})["updateAudit"]


def _own(text, expected=None):
    """A prompt the person typed: no library, a 16-hex key the browser makes up."""
    return {"datasetId": None, "rowKey": secrets.token_hex(8), "testInput": text,
            "expectedOutput": expected, "edited": False, "method": None}


@pytest.fixture(scope="module")
def library(authenticated_graphql_client):
    """A library whose prompts can be listed, found at runtime; most dev libraries can't be."""
    for search in ("kcc", None):
        items = _gql(authenticated_graphql_client, LIBRARIES, s=search)["promptDatasetsPage"]["items"]
        for item in items:
            rows = _gql(authenticated_graphql_client, ROWS, id=item["id"])["promptDatasetRows"]
            if rows["status"] == "OK" and len(rows["items"]) >= 2:
                return {"id": item["id"], **rows}
    pytest.skip("No prompt library on this environment lists its prompts (status OK)")


@pytest.fixture
def draft(authenticated_graphql_client, sandbox_org, cleanup_evaluation):
    """A bulk draft with a module chosen, so runAudit gets as far as the prompt checks."""
    client = authenticated_graphql_client
    model_id = first_org_model_id(client)
    if not model_id:
        pytest.skip("No non-Opus org model available")
    created = _gql(client, TestGraphQL.MUTATION_CREATE_BLANK_AUDIT, input={"modelId": model_id})
    audit_id = str(created["createBlankAudit"]["audit"]["id"])
    cleanup_evaluation.append(audit_id)
    done = _update(client, audit_id, name=f"API prompt selection {audit_id}",
                   evaluationMode="bulk", modules=["hallucination"])
    assert done["success"], done
    return audit_id


class TestPromptDatasetRows:
    def test_rows_carry_every_column_and_a_unique_key(self, library):
        columns, items = library["columns"], library["items"]
        assert library["promptColumn"] in columns, library["promptColumn"]
        assert library["expectedOutputColumn"] in (None, *columns)
        prompt_at = columns.index(library["promptColumn"])
        wrong = [r for r in items if len(r["values"]) != len(columns) or not (r["values"][prompt_at] or "").strip()]
        assert not wrong, f"Rows without a value per column or without a prompt: {[r['rowKey'] for r in wrong[:5]]}"
        keys = [r["rowKey"] for r in items]
        assert len(set(keys)) == len(keys), "rowKey repeats within one library"
        assert all(len(k) == 16 and int(k, 16) >= 0 for k in keys), keys[:5]


@pytest.mark.regression_write
class TestPickedPrompts:
    def test_picks_round_trip_then_clear(self, authenticated_graphql_client, draft, library):
        client = authenticated_graphql_client
        first, second = library["items"][:2]
        prompt_at = library["columns"].index(library["promptColumn"])
        picks = [
            {"datasetId": library["id"], "rowKey": first["rowKey"], "testInput": first["values"][prompt_at],
             "expectedOutput": None, "edited": False, "method": "FIRST"},
            # Reworded for this evaluation: keeps the key of the prompt it was made from
            {"datasetId": library["id"], "rowKey": second["rowKey"], "testInput": "Reworded: what is a KCC loan?",
             "expectedOutput": "A Kisan Credit Card loan.", "edited": True, "method": None},
            _own("Typed by hand: name one crop grown in Kerala."),
        ]
        saved = _update(client, draft, testDatasetIds=[library["id"]], pickedPrompts=picks)
        assert saved["success"], saved
        assert _audit(client, draft)["pickedPrompts"] == picks

        # Left out: unchanged
        assert _update(client, draft, name=f"Renamed {draft}")["success"]
        assert _audit(client, draft)["pickedPrompts"] == picks

        # Empty: cleared
        assert _update(client, draft, pickedPrompts=[])["success"]
        assert _audit(client, draft)["pickedPrompts"] == []

    @pytest.mark.parametrize("case,message", [
        ("duplicate", "The same prompt was selected twice."),
        ("blank", "A selected prompt can't be empty."),
        ("bad_key", "A selected prompt couldn't be recognised."),
    ])
    def test_refused_picks_save_nothing(self, authenticated_graphql_client, draft, case, message):
        client = authenticated_graphql_client
        before = _audit(client, draft)
        pick = _own("Typed by hand.")
        picks = {
            "duplicate": [pick, dict(pick)],
            "blank": [_own("   \u200b ")],
            "bad_key": [{**pick, "rowKey": "not-a-row-key"}],
        }[case]
        refused = _update(client, draft, name=f"Must not be saved {draft}", pickedPrompts=picks)
        assert not refused["success"] and message in refused["message"], refused
        after = _audit(client, draft)
        assert (after["name"], after["pickedPrompts"]) == (before["name"], before["pickedPrompts"]), after

    def test_run_refused_over_prompt_limit(self, authenticated_graphql_client, draft):
        """No checks chosen: the limit is 10 prompts, so 11 must not be queued."""
        client = authenticated_graphql_client
        assert _update(client, draft, pickedPrompts=[_own(f"Prompt {n}") for n in range(11)])["success"]
        refused = _gql(client, RUN, input={"auditId": draft})["runAudit"]
        assert not refused["success"], refused
        assert "selected 11 prompts, but at most 10" in refused["message"], refused
        assert _audit(client, draft)["status"] == "DRAFT"

    def test_failed_run_reopens_as_the_same_draft(self, authenticated_graphql_client, draft):
        """
        A library that doesn't exist fails while the prompts are prepared, before any model call.
        Only a failed one reopens. Reopening keeps the id and the choices and lists the failed run;
        a second click changes nothing.
        """
        client = authenticated_graphql_client
        never_ran = _gql(client, REOPEN, id=draft)["reopenFailedAudit"]
        assert not never_ran["success"] and "hasn't failed" in never_ran["message"], never_ran

        missing = str(uuid.uuid4())
        assert _update(client, draft, testDatasetIds=[missing])["success"]
        queued = _gql(client, RUN, input={"auditId": draft})["runAudit"]
        assert queued["success"], queued

        deadline, audit = time.time() + 180, None
        while time.time() < deadline:
            audit = _audit(client, draft)
            if audit["status"] not in ("QUEUED", "IN_PROGRESS", "DRAFT"):
                break
            time.sleep(5)
        assert audit["status"] == "FAILED", f"Run with a missing library ended {audit['status']}"
        failed = audit["failedRuns"]
        assert len(failed) == 1 and failed[0]["why"].strip() and failed[0]["whatToDo"].strip(), failed
        assert failed[0]["answersSaved"] == 0, failed

        reopened = _gql(client, REOPEN, id=draft)["reopenFailedAudit"]
        assert reopened["success"], reopened
        assert (str(reopened["audit"]["id"]), reopened["audit"]["status"]) == (draft, "DRAFT"), reopened
        after = _audit(client, draft)
        assert after["testDatasetIds"] == [missing], after
        assert [r["runNumber"] for r in after["failedRuns"]] == [failed[0]["runNumber"]], after["failedRuns"]

        again = _gql(client, REOPEN, id=draft)["reopenFailedAudit"]
        assert again["success"], again
        assert _audit(client, draft)["failedRuns"] == after["failedRuns"]


def test_failed_evaluations_say_why(authenticated_graphql_client):
    """Every FAILED evaluation explains itself, older ones too (worked out from what they saved)."""
    client = authenticated_graphql_client
    listed = _gql(client, AUDITS, f=[{"field": "status", "condition": "exact", "value": "FAILED"}])
    ids = [a["id"] for a in listed["audits"]["data"]][:5]
    if not ids:
        pytest.skip("No FAILED evaluation on this environment")
    for audit_id in ids:
        runs = _audit(client, audit_id)["failedRuns"]
        assert runs and runs[-1]["why"].strip() and runs[-1]["whatToDo"].strip(), (audit_id, runs)
        assert "Traceback" not in runs[-1]["why"], (audit_id, runs[-1]["why"])

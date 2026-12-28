"""GraphQL helpers for prompt selection and failed runs (ParakhAI-Backend#171), shared by the API and e2e tests."""

import secrets
import time

import pytest

from tests.data.test_data import TestGraphQL, first_org_model_id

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


def gql(client, query, **variables):
    result = client(query, variables=variables or None, method="POST")
    assert not result.get("errors"), f"GraphQL errors: {result.get('errors')}"
    return result["data"]


def get_audit(client, audit_id):
    return gql(client, AUDIT, id=audit_id)["audit"]


def update_audit(client, audit_id, **fields):
    return gql(client, UPDATE, input={"auditId": audit_id, **fields})["updateAudit"]


def own_prompt(text, expected=None):
    """A prompt the person typed: no library, a 16-hex key the browser makes up."""
    return {"datasetId": None, "rowKey": secrets.token_hex(8), "testInput": text,
            "expectedOutput": expected, "edited": False, "method": None}


def new_bulk_draft(client, cleanup_evaluation):
    """A bulk draft with a module chosen, so runAudit gets as far as the prompt checks; cancelled afterwards."""
    model_id = first_org_model_id(client)
    if not model_id:
        pytest.skip("No non-Opus org model available")
    created = gql(client, TestGraphQL.MUTATION_CREATE_BLANK_AUDIT, input={"modelId": model_id})
    audit_id = str(created["createBlankAudit"]["audit"]["id"])
    cleanup_evaluation.append(audit_id)
    done = update_audit(client, audit_id, name=f"Prompt selection test {audit_id}",
                        evaluationMode="bulk", modules=["hallucination"])
    assert done["success"], done
    return audit_id


def fail_with_missing_library(client, audit_id, missing_library_id, timeout_s=180):
    """
    Run the draft with a library that doesn't exist: it fails while the prompts are
    prepared, before any model call. Returns the audit once it has stopped.
    """
    assert update_audit(client, audit_id, testDatasetIds=[missing_library_id])["success"]
    queued = gql(client, RUN, input={"auditId": audit_id})["runAudit"]
    assert queued["success"], queued
    deadline, audit = time.time() + timeout_s, None
    while time.time() < deadline:
        audit = get_audit(client, audit_id)
        if audit["status"] not in ("QUEUED", "IN_PROGRESS", "DRAFT"):
            break
        time.sleep(5)
    return audit

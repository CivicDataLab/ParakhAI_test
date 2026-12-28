"""GraphQL helpers for prompt selection and failed runs (ParakhAI-Backend#171), shared by the API and e2e tests."""

import os
import secrets
import time

import pytest

from tests.data.test_data import TestGraphQL
from utils.config import Config

# Drafts these tests create use the pinned dev eval model (PARAKH_EVAL_MODEL_ID);
# PROMPT_SELECTION_MODEL_ID overrides it, 15043 ("Claude Opus 4.8 - test") when neither is set
MODEL_ID = os.getenv("PROMPT_SELECTION_MODEL_ID") or Config.EVAL_MODEL_ID or "15043"
MODELS = "query ($l: Int) { aiModels(limit: $l) { id } }"

AUDIT = """
query ($id: ID!) {
  audit(auditId: $id) {
    id name status testDatasetIds
    pickedPrompts { datasetId rowKey testInput expectedOutput edited method }
    failedRuns { runNumber why whatToDo answersSaved failedAt }
  }
}
"""
ROWS = """
query ($id: UUID!) {
  promptDatasetRows(datasetId: $id) {
    status columns promptColumn expectedOutputColumn hasMore items { rowKey values }
  }
}
"""
LIBRARIES = "query ($s: String) { promptDatasetsPage(search: $s, limit: 40, offset: 0) { items { id title } } }"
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
    if MODEL_ID not in {str(m["id"]) for m in gql(client, MODELS, l=200)["aiModels"]}:
        pytest.skip(f"Model {MODEL_ID} isn't in this organisation; set PARAKH_EVAL_MODEL_ID")
    created = gql(client, TestGraphQL.MUTATION_CREATE_BLANK_AUDIT, input={"modelId": MODEL_ID})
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


def find_listable_library(client):
    """A library whose prompts can be listed (status OK), found at runtime; most dev libraries can't be."""
    for search in ("kcc", None):
        for item in gql(client, LIBRARIES, s=search)["promptDatasetsPage"]["items"]:
            rows = gql(client, ROWS, id=item["id"])["promptDatasetRows"]
            if rows["status"] == "OK" and len(rows["items"]) >= 2:
                return {"id": item["id"], "title": item["title"], **rows}
    pytest.skip("No prompt library on this environment lists its prompts (status OK)")

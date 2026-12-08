"""
API coverage for board cards that sat in "Ready to test" (ParakhAI board 43).

Each class names the card it pins. Cards that still reproduce are xfail'd
and carry an app_bugs.md row.
"""

import pytest

from tests.data.test_data import TestGraphQL

pytestmark = [pytest.mark.api, pytest.mark.regression, pytest.mark.auth]


def _models(client):
    r = client(
        "query($l:Int){ aiModels(limit:$l){ id name displayName status isPublic isActive"
        " providerModelId } }",
        variables={"l": 200},
    )
    return ((r.get("data") or {}).get("aiModels")) or []


class TestModelListing:
    def test_208_listing_only_returns_active_published_models(self, authenticated_graphql_client):
        """ParakhAI-frontend#208: drafts / unpublished versions must not be listed."""
        models = _models(authenticated_graphql_client)
        assert models, "aiModels returned nothing"
        leaked = [
            (m["id"], m["status"], m["isPublic"], m["isActive"])
            for m in models
            if not (m["status"] == "ACTIVE" and m["isPublic"] and m["isActive"])
        ]
        assert not leaked, f"non-published models in listing: {leaked}"

    def test_385_display_names_present_and_unique(self, authenticated_graphql_client):
        """ParakhAI-frontend#385: same model listed twice / with a wrong name."""
        names = [(m["displayName"] or "").strip() for m in _models(authenticated_graphql_client)]
        assert all(names), f"model without displayName: {names}"
        dupes = {n for n in names if names.count(n) > 1}
        assert not dupes, f"duplicate model display names: {dupes}"


# Slugs verified failing on dev 2026-12-08 (provider answers 404 / bad endpoint).
_KNOWN_BROKEN = {
    "mistralai/mistral-7b-instruct-v0.3": "ParakhAI-frontend#313/#406 (app_bugs #45)",
    "anthropic/claude-3.5-haiku": "ParakhAI-frontend#405 (app_bugs #46)",
    "x-ai/grok-4.1-fast": "ParakhAI-frontend#313 (app_bugs #47)",
}
_SLUGS = [
    pytest.param(s, marks=pytest.mark.xfail(reason=_KNOWN_BROKEN[s], strict=False))
    if s in _KNOWN_BROKEN
    else s
    for s in (
        "mistralai/mistral-7b-instruct-v0.3",
        "anthropic/claude-3.5-haiku",
        "x-ai/grok-4.1-fast",
        "google/gemma-3-27b-it",
        "openai/gpt-5-mini",
        "x-ai/grok-4.3",
        "qwen/qwen3-235b-a22b-2507",
        "meta-llama/llama-3.1-70b-instruct",
    )
]


class TestPlaygroundModelCall:
    """Playground can call each listed model (cards #313, #405, #406)."""

    pytestmark = [pytest.mark.regression_write]

    @pytest.mark.parametrize("slug", _SLUGS)
    def test_playground_call_succeeds(
        self, authenticated_graphql_client, sandbox_org, cleanup_evaluation, slug
    ):
        c = authenticated_graphql_client
        model = next((m for m in _models(c) if m["providerModelId"].strip() == slug), None)
        if not model:
            pytest.skip(f"{slug} not deployed on this environment")
        cr = c(
            TestGraphQL.MUTATION_CREATE_BLANK_AUDIT,
            variables={"input": {"modelId": model["id"]}},
            method="POST",
        )
        audit_id = (((cr.get("data") or {}).get("createBlankAudit") or {}).get("audit") or {}).get("id")
        assert audit_id, f"createBlankAudit failed: {cr}"
        cleanup_evaluation.append(str(audit_id))
        c(
            TestGraphQL.MUTATION_UPDATE_AUDIT,
            variables={"input": {"auditId": audit_id, "evaluationMode": "manual", "name": "model-call check"}},
            method="POST",
        )
        r = c(
            TestGraphQL.MUTATION_CALL_MODEL_FOR_MANUAL_EVAL,
            variables={"input": {"auditId": audit_id, "inputPrompt": "Say hello in one short sentence."}},
            method="POST",
        )
        res = (r.get("data") or {}).get("callModelForManualEval") or {}
        if "HTTP 429" in str(res.get("message")):
            pytest.skip("upstream provider rate-limited (429)")
        assert res.get("success") is True, f"{slug}: {res.get('message')}"
        assert (res.get("output") or "").strip(), f"{slug}: empty output"


class TestPlaygroundReport:
    def test_76_report_generates_for_completed_playground_evaluation(
        self, authenticated_graphql_client
    ):
        """ParakhAI-Backend#76: 'ManualTestCaseType has no attribute evaluator_severity'."""
        c = authenticated_graphql_client
        rows = c(
            "query($f:[FilterSpec!]){ audits(filters:$f, limit:50){ data { id evaluationMode } } }",
            variables={"f": [{"field": "status", "condition": "exact", "value": "COMPLETED"}]},
        )["data"]["audits"]["data"]
        pg = [r["id"] for r in rows if r["evaluationMode"] == "PLAYGROUND"]
        if not pg:
            pytest.skip("no COMPLETED playground evaluation on this environment")
        r = c(TestGraphQL.QUERY_GENERATE_AUDIT_REPORT, variables={"auditId": pg[-1]})
        res = ((r.get("data") or {}).get("generateAuditReport")) or {}
        assert res.get("success") is True, f"report failed: {res.get('message') or r}"
        assert "evaluator_severity" not in str(res.get("message"))


class TestDuplicateAuditor:
    def test_54_adding_existing_auditor_is_a_clean_rejection(
        self, authenticated_graphql_client, sandbox_org
    ):
        """ParakhAI-Backend#54: duplicate auditor surfaced as a raw server error."""
        c = authenticated_graphql_client
        auditors = c(
            "query($o:ID!){ organizationAuditors(organizationId:$o){ count auditors{ email } } }",
            variables={"o": sandbox_org},
        )["data"]["organizationAuditors"]
        if not auditors["auditors"]:
            pytest.skip("organisation has no auditors to duplicate")
        email = auditors["auditors"][0]["email"]
        r = c(
            TestGraphQL.MUTATION_ADD_AUDITOR_TO_ORGANIZATION,
            variables={"organizationId": sandbox_org, "input": {"email": email}},
            method="POST",
        )
        assert "errors" not in r, f"duplicate add raised a GraphQL error: {r.get('errors')}"
        res = r["data"]["addAuditorToOrganization"]
        assert res["success"] is False
        assert "already" in res["message"].lower()
        after = c(
            "query($o:ID!){ organizationAuditors(organizationId:$o){ count } }",
            variables={"o": sandbox_org},
        )["data"]["organizationAuditors"]["count"]
        assert after == auditors["count"]

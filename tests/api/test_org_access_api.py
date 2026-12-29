"""
Organisation access control (ParakhAI-Backend#167).

Since #167 the API keeps the `organization` header only when the signed-in
caller belongs to that organisation: a maker of it (any role but auditor), or
an auditor holding an ACCEPTED assignment from it. Anyone else is refused
before any resolver runs, with HTTP 200 and the GraphQL error
"You don't have access to this organization." (code FORBIDDEN). Inside an
organisation, an auditor sees only the models assigned to them, and none of
the organisation's metrics, assignment list or details.

Before #167 the header was trusted as sent: any signed-in user could read
another organisation's evaluations, metrics and assignments by naming it.

Two accounts: TEST_EMAIL_1 (maker) and TEST_EMAIL_2 (member of fewer
organisations). Organisations are picked at runtime from each account's
`myOrganizations`.
"""

import pytest

from tests.data.test_data import TestGraphQL
from utils.helpers import graphql_as, session_access_token

pytestmark = [pytest.mark.api, pytest.mark.security, pytest.mark.auth]

REFUSED = "You don't have access to this organization."


def _token(page) -> str:
    token = session_access_token(page)
    if not token:
        pytest.skip("No access_token on the NextAuth session — login did not complete")
    return token


def _data(body: dict) -> dict:
    return body.get("data") or {}


def _org_ids(token: str) -> list[str]:
    return [o["id"] for o in _data(graphql_as(token, TestGraphQL.QUERY_MY_ORGANIZATIONS)).get("myOrganizations") or []]


def _is_refused(body: dict) -> bool:
    return body.get("data") is None and any(
        e.get("message") == REFUSED and (e.get("extensions") or {}).get("code") == "FORBIDDEN"
        for e in body.get("errors") or []
    )


def _accepted_auditor_of(maker_token: str, org: str) -> bool:
    """An ACCEPTED assignment lets the second account in too, but myOrganizations doesn't list it."""
    from utils.config import Config

    rows = _data(graphql_as(maker_token, TestGraphQL.QUERY_AUDITOR_ASSIGNMENTS, {"status": "ACCEPTED"}, org)).get(
        "auditorAssignments"
    ) or []
    return any((r.get("auditorEmail") or "").lower() == Config.TEST_EMAIL_2.lower() for r in rows)


class TestForeignOrganizationHeader:
    def test_naming_an_organization_you_dont_belong_to_is_refused(
        self, authenticated_page_fast, authenticated_page_u2
    ):
        maker, outsider = _token(authenticated_page_fast), _token(authenticated_page_u2)
        outsider_orgs = set(_org_ids(outsider))
        # A stale token degrades to anonymous, which is not refused but silently loses the header
        assert outsider_orgs, "Second account's myOrganizations is empty: it is not signed in, so nothing is proven"

        # An organisation of the maker's with evaluations in it, which the outsider isn't a member of
        foreign = audit_id = None
        for org in _org_ids(maker):
            if org in outsider_orgs or _accepted_auditor_of(maker, org):
                continue
            audits = (_data(graphql_as(maker, TestGraphQL.QUERY_AUDITS, {"limit": 5}, org)).get("audits") or {}).get("data")
            if audits:
                foreign, audit_id = org, audits[0]["id"]
                break
        if not foreign:
            pytest.skip("No organisation with evaluations that the second account is outside of")

        probes = {
            "audits": (TestGraphQL.QUERY_AUDITS, {"limit": 5}),
            "audit": (TestGraphQL.QUERY_AUDIT, {"auditId": audit_id}),
            "auditMetrics": (TestGraphQL.QUERY_AUDIT_METRICS, None),
            "auditorAssignments": (TestGraphQL.QUERY_AUDITOR_ASSIGNMENTS, None),
        }
        answered = {}
        for name, (query, variables) in probes.items():
            body = graphql_as(outsider, query, variables, org=foreign)
            if not _is_refused(body):
                answered[name] = str(body)[:200]
        assert not answered, (
            f"Organisation {foreign} was named by an account outside it, and these were answered "
            f"instead of refused with {REFUSED!r}: {answered}"
        )


@pytest.mark.regression_write
class TestAuditorInsideOrganization:
    def test_auditor_sees_only_their_assigned_model(
        self,
        authenticated_page_fast,
        authenticated_page_u2,
        authenticated_graphql_client,
        sandbox_org,
        cleanup_assignment,
        cleanup_evaluator,
    ):
        from utils.config import Config

        maker, auditor = _token(authenticated_page_fast), _token(authenticated_page_u2)
        if sandbox_org in _org_ids(auditor):
            pytest.skip(f"Second account is already a member of sandbox org {sandbox_org}, not an outside auditor")

        models = [
            m for m in _data(graphql_as(maker, TestGraphQL.QUERY_AI_MODELS_WITH_VERSIONS, {"limit": 20}, sandbox_org)).get("aiModels") or []
            if m.get("versions")
        ]
        if len(models) < 2:
            pytest.skip("Sandbox org needs two models with versions: one to assign, one to stay hidden")
        assigned, hidden = models[0], models[1]

        # Invite the second account and accept the assignment as the maker (cleanup declines it)
        added = _data(authenticated_graphql_client(
            TestGraphQL.MUTATION_ADD_AUDITOR_TO_ORGANIZATION,
            variables={"organizationId": sandbox_org, "input": {"email": Config.TEST_EMAIL_2}},
            method="POST",
        )).get("addAuditorToOrganization") or {}
        if added.get("success"):
            auditors = (_data(authenticated_graphql_client(
                TestGraphQL.QUERY_ORGANIZATION_AUDITORS, variables={"organizationId": sandbox_org}
            )).get("organizationAuditors") or {}).get("auditors") or []
            record = next((a for a in auditors if a.get("email") == Config.TEST_EMAIL_2), None)
            if record:
                cleanup_evaluator.append((sandbox_org, record["id"]))
        assigned_resp = _data(authenticated_graphql_client(
            TestGraphQL.MUTATION_ASSIGN_AUDITOR_TO_VERSION,
            variables={"input": {
                "modelId": assigned["id"],
                "modelName": assigned.get("name", ""),
                "modelVersionId": assigned["versions"][0]["id"],
                "auditorEmail": Config.TEST_EMAIL_2,
            }},
            method="POST",
        )).get("assignAuditorToVersion") or {}
        assignment_id = (assigned_resp.get("assignment") or {}).get("id")
        if not assignment_id:
            pytest.skip(f"Could not assign the second account: {assigned_resp.get('message')}")
        cleanup_assignment.append(assignment_id)
        accepted = _data(authenticated_graphql_client(
            TestGraphQL.MUTATION_UPDATE_AUDITOR_ASSIGNMENT_STATUS,
            variables={"assignmentId": assignment_id, "status": "ACCEPTED"},
            method="POST",
        )).get("updateAuditorAssignmentStatus") or {}
        assert accepted.get("success"), f"Maker could not accept assignment {assignment_id}: {accepted}"

        def ask(query, variables=None):
            body = graphql_as(auditor, query, variables, org=sandbox_org)
            assert not _is_refused(body), "An accepted assignment must let the auditor name its organisation"
            return _data(body)

        seen = {m["id"] for m in ask(TestGraphQL.QUERY_AI_MODELS_WITH_VERSIONS, {"limit": 20}).get("aiModels") or []}
        hidden_model = ask(TestGraphQL.QUERY_AI_MODEL, {"modelId": hidden["id"]}).get("aiModel")
        metrics = ask(TestGraphQL.QUERY_AUDIT_METRICS).get("auditMetrics") or {}
        org_assignments = ask(TestGraphQL.QUERY_AUDITOR_ASSIGNMENTS).get("auditorAssignments")
        org_details = ask(TestGraphQL.QUERY_ORGANIZATION, {"id": sandbox_org}).get("organization")

        problems = []
        if seen != {assigned["id"]}:
            problems.append(f"aiModels listed {sorted(seen)}, expected only the assigned model {assigned['id']}")
        if hidden_model is not None:
            problems.append(f"aiModel({hidden['id']}) returned an unassigned model")
        if any(metrics.get(k) for k in ("evaluationRuns", "testCasesCount", "models", "issuesFlagged")):
            problems.append(f"auditMetrics exposed the organisation's figures: {metrics}")
        if org_assignments:
            problems.append(f"auditorAssignments exposed {len(org_assignments)} of the organisation's assignments")
        if org_details is not None:
            problems.append("organization(id) returned the organisation's details to an auditor")
        assert not problems, f"Auditor with one accepted assignment in org {sandbox_org}: " + "; ".join(problems)

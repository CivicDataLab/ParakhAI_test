"""
No-access screens added by ParakhAI-frontend#497 (with ParakhAI-Backend#167).

- An organisation's AI Maker dashboard shows "You don't have access to this
  organization." to anyone who isn't one of its makers, instead of the
  dashboard.
- An evaluator's model page shows "You haven't been invited to evaluate this
  model." to an account with no invitation for that model, instead of the
  model's details.

Before #497 both pages rendered for anyone who typed the URL. Organisations
and models are picked at runtime.
"""

import pytest

from pages.ai_maker_page import AIMakerPage
from pages.auditor_model_detail_page import AuditorModelDetailPage
from tests.data.test_data import TestGraphQL
from utils.helpers import graphql_as, session_access_token

pytestmark = [pytest.mark.e2e, pytest.mark.regression, pytest.mark.auth, pytest.mark.security]


def _data(body: dict) -> dict:
    return body.get("data") or {}


def test_org_dashboard_refuses_a_non_member(authenticated_page_u2, authenticated_graphql_client):
    outsider = session_access_token(authenticated_page_u2)
    if not outsider:
        pytest.skip("No access_token on the second account's session — login did not complete")
    outsider_orgs = {o["id"] for o in _data(graphql_as(outsider, TestGraphQL.QUERY_MY_ORGANIZATIONS)).get("myOrganizations") or []}
    assert outsider_orgs, "Second account's myOrganizations is empty: it is not signed in, so nothing is proven"
    maker_orgs = [o["id"] for o in _data(authenticated_graphql_client(TestGraphQL.QUERY_MY_ORGANIZATIONS)).get("myOrganizations") or []]
    foreign = next((org for org in maker_orgs if org not in outsider_orgs), None)
    if not foreign:
        pytest.skip("Every organisation of the first account also has the second account as a member")

    page = AIMakerPage(authenticated_page_u2, org_id=foreign).go_to_dashboard()
    assert page.is_access_denied(), (
        f"Organisation {foreign}'s AI Maker dashboard must show {page.ORG_ACCESS_DENIED!r} "
        "to an account that isn't one of its makers"
    )
    assert not page.is_overview_visible(), f"Organisation {foreign}'s dashboard overview rendered for a non-member"


def test_model_page_refuses_an_uninvited_account(authenticated_page_fast, authenticated_graphql_client):
    invited = {a.get("modelId") for a in _data(authenticated_graphql_client(
        "query { myAssignments { modelId } }"
    )).get("myAssignments") or []}
    models = _data(authenticated_graphql_client(TestGraphQL.QUERY_AI_MODELS_WITH_VERSIONS, variables={"limit": 20})).get("aiModels") or []
    model = next((m for m in models if m["id"] not in invited), None)
    if not model:
        pytest.skip("The account has an invitation for every model it can list")

    page = AuditorModelDetailPage(authenticated_page_fast).go_to_model_detail(model["id"])
    assert page.is_not_invited(), (
        f"Model {model['id']}'s evaluator page must show {page.NOT_INVITED!r} to an account never invited to it"
    )
    assert not page.is_assigned_versions_section_visible(), f"Model {model['id']}'s details rendered for an uninvited account"

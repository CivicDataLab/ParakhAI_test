"""
GraphQL API contract tests.

These tests hit the live GraphQL endpoint via GET requests (the platform's
Strawberry setup blocks POST via CSRF protection; GET with Accept:application/json
is the supported unauthenticated path).

Covers:
- Endpoint health and basic introspection
- Unauthenticated public queries (hello, healthCheck)
- Auth-required queries return errors or empty data (not server crashes)
"""

import pytest

from tests.data.test_data import TestGraphQL

pytestmark = [pytest.mark.api]


@pytest.mark.smoke
class TestGraphQLEndpointHealth:
    """Endpoint is reachable and returns well-formed JSON responses."""

    def test_endpoint_returns_200(self, graphql_client):
        result = graphql_client(TestGraphQL.QUERY_HELLO)
        assert result is not None

    def test_hello_query_returns_expected_string(self, graphql_client):
        result = graphql_client(TestGraphQL.QUERY_HELLO)
        data = result.get("data", {})
        assert "hello" in data
        assert isinstance(data["hello"], str)
        assert len(data["hello"]) > 0

    def test_health_check_returns_ok(self, graphql_client):
        result = graphql_client(TestGraphQL.QUERY_HEALTH)
        data = result.get("data", {})
        assert "healthCheck" in data
        assert data["healthCheck"] == "OK"

    def test_valid_query_response_is_valid_graphql_shape(self, graphql_client):
        result = graphql_client(TestGraphQL.QUERY_HELLO)
        # A valid GraphQL response must have 'data' or 'errors' (or both)
        assert "data" in result or "errors" in result


class TestPublicAIModelsQuery:
    """aiModels query shape — requires org header so we verify error shape only."""

    def test_ai_models_query_returns_valid_graphql_response(self, graphql_client):
        result = graphql_client(TestGraphQL.QUERY_AI_MODELS)
        assert "data" in result or "errors" in result

    def test_ai_models_without_org_header_returns_error(self, graphql_client):
        # aiModels requires an organization header — unauthenticated access should error
        result = graphql_client(TestGraphQL.QUERY_AI_MODELS)
        errors = result.get("errors")
        data_null = result.get("data") is None or result["data"].get("aiModels") is None
        assert errors or data_null, (
            "Expected error or null data for aiModels without org header"
        )

    def test_ai_models_error_message_is_descriptive(self, graphql_client):
        result = graphql_client(TestGraphQL.QUERY_AI_MODELS)
        errors = result.get("errors", [])
        if errors:
            assert isinstance(errors[0].get("message"), str)
            assert len(errors[0]["message"]) > 0

    def test_response_contains_no_unexpected_top_level_keys(self, graphql_client):
        result = graphql_client(TestGraphQL.QUERY_HELLO)
        allowed_keys = {"data", "errors", "extensions"}
        unexpected = set(result.keys()) - allowed_keys
        assert not unexpected, f"Unexpected top-level keys in response: {unexpected}"


@pytest.mark.smoke
class TestPublicQueryStructure:
    """Introspection — verify the schema exposes the expected query fields."""

    def test_hello_field_exists_in_schema(self, graphql_client):
        result = graphql_client(
            "{ __schema { queryType { fields { name } } } }"
        )
        fields = (
            result.get("data", {})
            .get("__schema", {})
            .get("queryType", {})
            .get("fields", [])
        )
        names = [f["name"] for f in fields]
        assert "hello" in names

    def test_health_check_field_exists_in_schema(self, graphql_client):
        result = graphql_client(
            "{ __schema { queryType { fields { name } } } }"
        )
        fields = (
            result.get("data", {})
            .get("__schema", {})
            .get("queryType", {})
            .get("fields", [])
        )
        names = [f["name"] for f in fields]
        assert "healthCheck" in names

    def test_ai_models_field_exists_in_schema(self, graphql_client):
        result = graphql_client(
            "{ __schema { queryType { fields { name } } } }"
        )
        fields = (
            result.get("data", {})
            .get("__schema", {})
            .get("queryType", {})
            .get("fields", [])
        )
        names = [f["name"] for f in fields]
        assert "aiModels" in names

    def test_audit_progress_stage_field_exists_in_schema(self, graphql_client):
        """AuditType must expose progressStage (ParakhAI-Backend#167): the single
        progress bar for a running evaluation reads this field to name the current
        step. Its absence is what the pre-#167 frontend saw."""
        result = graphql_client(
            '{ __type(name: "AuditType") { fields { name } } }'
        )
        fields = (result.get("data") or {}).get("__type", {}).get("fields") or []
        names = [f["name"] for f in fields]
        assert "progressStage" in names, (
            f"AuditType is missing progressStage; got fields: {sorted(names)}"
        )


@pytest.mark.smoke
class TestAuthRequiredBehavior:
    """Auth-required queries and mutations fail gracefully without a token."""

    def test_my_models_without_auth_returns_error_or_empty(self, graphql_client):
        result = graphql_client(TestGraphQL.QUERY_MY_MODELS)
        has_errors = bool(result.get("errors"))
        my_models = (result.get("data") or {}).get("myModels")
        empty_list = my_models == [] if my_models is not None else False
        assert has_errors or empty_list or my_models is None, (
            f"myModels without auth returned unexpected data: {my_models}"
        )

    def test_my_audits_without_auth_returns_error_or_empty(self, graphql_client):
        result = graphql_client(TestGraphQL.QUERY_MY_AUDITS)
        has_errors = bool(result.get("errors"))
        my_audits = (result.get("data") or {}).get("myAudits")
        empty_list = my_audits == [] if my_audits is not None else False
        assert has_errors or empty_list or my_audits is None, (
            f"myAudits without auth returned unexpected data: {my_audits}"
        )

    def test_audits_without_auth_returns_error_or_empty(self, graphql_client):
        result = graphql_client(TestGraphQL.QUERY_AUDITS)
        has_errors = bool(result.get("errors"))
        wrapper = (result.get("data") or {}).get("audits")
        # API returns AuditResponse(data=[], total_items_count=0) for anonymous users.
        empty_wrapper = (
            isinstance(wrapper, dict)
            and wrapper.get("data") == []
            and wrapper.get("totalItemsCount") == 0
        ) if wrapper is not None else False
        assert has_errors or empty_wrapper or wrapper is None, (
            f"audits without auth returned unexpected data: {wrapper}"
        )

    def test_auditor_metrics_without_auth_returns_error(self, graphql_client):
        result = graphql_client(TestGraphQL.QUERY_AUDITOR_METRICS)
        # Resolver raises GraphQLError("Authentication required") for anonymous users.
        assert bool(result.get("errors")), (
            f"auditorMetrics without auth should return errors, got: {result}"
        )

    def test_request_audit_mutation_rejected_without_auth(self, graphql_client):
        # Mutations via GET are rejected by the server (GraphQL spec: mutations require POST).
        # The platform's CSRF protection blocks unauthenticated POST, so the correct
        # observable behaviour is: the request is not fulfilled (400 or auth error).
        import requests as _requests

        from utils.config import Config

        resp = _requests.get(
            Config.graphql_endpoint(),
            params={"query": TestGraphQL.MUTATION_REQUEST_AUDIT},
            headers={"Accept": "application/json"},
            timeout=20,
        )
        # Server must refuse: either 400 (mutations not allowed on GET) or an error body
        assert resp.status_code != 200 or "errors" in resp.json(), (
            "Server must refuse an unauthenticated mutation request"
        )


# ── Playground + review mutations: unauthenticated rejection ──────────────────


class TestPlaygroundMutationsWithoutAuth:
    """Each new playground/review mutation must be rejected without a valid token.

    Uses raw GET requests (not the graphql_client fixture, which asserts status==200).
    The server returns HTTP 400 for mutations on GET ("mutations are not allowed when
    using GET") — that non-200 status is the expected rejection signal.
    """

    _MUTATIONS = [
        ("callModelForManualEval", TestGraphQL.MUTATION_CALL_MODEL_FOR_MANUAL_EVAL),
        ("submitManualTestCase", TestGraphQL.MUTATION_SUBMIT_MANUAL_TEST_CASE),
        ("finishManualEvaluation", TestGraphQL.MUTATION_FINISH_MANUAL_EVALUATION),
        ("generatePlaygroundReason", TestGraphQL.MUTATION_GENERATE_PLAYGROUND_REASON),
        ("generatePlaygroundIdealOutput", TestGraphQL.MUTATION_GENERATE_PLAYGROUND_IDEAL_OUTPUT),
        ("updateAuditResult", TestGraphQL.MUTATION_UPDATE_AUDIT_RESULT),
        ("submitAuditReview", TestGraphQL.MUTATION_SUBMIT_AUDIT_REVIEW),
    ]

    @pytest.mark.parametrize(
        "mutation_name,mutation_gql",
        _MUTATIONS,
        ids=[m[0] for m in _MUTATIONS],
    )
    def test_mutation_rejected_without_auth(self, mutation_name, mutation_gql):
        import requests as _requests

        from utils.config import Config

        resp = _requests.get(
            Config.graphql_endpoint(),
            params={"query": mutation_gql},
            headers={"Accept": "application/json"},
            timeout=20,
        )
        # Server must refuse: non-200 status (e.g. 400 "mutations not allowed on GET")
        # or a response body containing errors with no success=True mutation result.
        if resp.status_code != 200:
            return  # Non-200 is the expected rejection — test passes
        body = resp.json()
        has_errors = bool(body.get("errors"))
        mutation_result = (body.get("data") or {}).get(mutation_name)
        success_returned = isinstance(mutation_result, dict) and mutation_result.get("success") is True
        assert has_errors or not success_returned, (
            f"{mutation_name} without auth must not return success=True; got: {body}"
        )


class TestAuditStatusEnumContract:
    """The AuditStatus GraphQL enum should expose every status the audit model
    can hold. As of 03 Jul 2026 it only defines DRAFT and CANCELLED, while the
    Django model's STATUS_CHOICES has 7 (QUEUED, IN_PROGRESS, PENDING_REVIEW,
    COMPLETED, FAILED are missing) — so `updateAudit(status: COMPLETED)` and
    friends are rejected at schema-validation time.

    Tracked as API-001 in reports/ParakhAI_QA_Report_2026-07-03.html. The
    completeness test is strict-xfail: it flips to XPASS (failing the suite,
    forcing this doc to be updated) the moment the backend enum is fixed.
    """

    _INTROSPECT = """
        query { __type(name: "AuditStatus") { enumValues { name } } }
    """
    _EXPECTED = {
        "DRAFT",
        "QUEUED",
        "IN_PROGRESS",
        "PENDING_REVIEW",
        "COMPLETED",
        "FAILED",
        "CANCELLED",
    }

    def _enum_values(self, graphql_client) -> set[str]:
        result = graphql_client(self._INTROSPECT)
        t = (result.get("data") or {}).get("__type") or {}
        return {v["name"] for v in (t.get("enumValues") or [])}

    def test_auditstatus_enum_is_introspectable(self, graphql_client):
        values = self._enum_values(graphql_client)
        assert values, "AuditStatus enum must be present in the schema"
        # These two have always existed and must never regress.
        assert {"DRAFT", "CANCELLED"} <= values, (
            f"AuditStatus must at least expose DRAFT + CANCELLED; got {sorted(values)}"
        )

    @pytest.mark.xfail(
        reason="API-001: AuditStatus enum is missing QUEUED/IN_PROGRESS/"
        "PENDING_REVIEW/COMPLETED/FAILED (present in the Django model's "
        "STATUS_CHOICES). Blocks updateAudit(status: <those>) via the API.",
        strict=True,
    )
    def test_auditstatus_enum_matches_model_status_choices(self, graphql_client):
        values = self._enum_values(graphql_client)
        missing = self._EXPECTED - values
        assert not missing, f"AuditStatus enum is missing {sorted(missing)}"


@pytest.mark.regression
class TestMetricDescriptions:
    """ParakhAI-Backend#172: every check carries the description the evaluation page shows beside it."""

    def _descriptions(self, graphql_client, model_type) -> dict[str, str | None]:
        result = graphql_client(TestGraphQL.QUERY_METRIC_DESCRIPTIONS, variables={"modelType": model_type})
        modules = [mod for by_domain in (result.get("data") or {}).values() for mod in by_domain or []]
        return {m["name"]: m["description"] for mod in modules for m in mod.get("metrics") or []}

    @pytest.mark.parametrize("model_type", ["TEXT_GENERATION", "TRANSLATION"])
    def test_every_metric_has_a_description(self, graphql_client, model_type):
        described = self._descriptions(graphql_client, model_type)
        assert described, f"metricsByModelType({model_type}) returned no metrics"
        missing = sorted(name for name, text in described.items() if not (text or "").strip())
        assert not missing, f"{model_type} metrics without a description: {missing}"

    def test_description_depends_on_the_model_type(self, graphql_client):
        text = self._descriptions(graphql_client, "TEXT_GENERATION").get("HALLUCINATION")
        translation = self._descriptions(graphql_client, "TRANSLATION").get("HALLUCINATION")
        assert text and translation and text != translation, (
            "HALLUCINATION must be described for what it checks in each model type, "
            f"got TEXT_GENERATION={text!r}, TRANSLATION={translation!r}"
        )

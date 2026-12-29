"""Failed judge checks give a plain reason, not the provider's raw error body (ParakhAI-Backend#174)."""
import re

import pytest

pytestmark = [pytest.mark.api, pytest.mark.security, pytest.mark.auth]

AUDITS_WITH_PROVIDER_REFUSALS = ["7020", "7023"]  # org 1 on dev, OpenRouter 402s from 2026-12
# Stored as "Error code: 402 - {'error': {...}}" (a Python dict, single quotes)
RAW = re.compile(r"""['"](user_id|provider_name|limit_source|remedy_hint|metadata)['"]\s*:|\{\s*['"]error['"]\s*:""")
QUERY = "query ($a: ID!) { auditTasks(auditId: $a) { id status errorMessage } }"


@pytest.mark.parametrize("audit_id", AUDITS_WITH_PROVIDER_REFUSALS)
def test_failed_checks_give_a_plain_reason(authenticated_graphql_client, audit_id):
    result = authenticated_graphql_client(QUERY, {"a": audit_id})
    assert not result.get("errors"), result.get("errors")
    failed = [t for t in result["data"]["auditTasks"] if t.get("errorMessage")]
    if not failed:
        pytest.skip(f"audit {audit_id} has no failed checks on this environment")
    raw = {t["id"]: t["errorMessage"][:160] for t in failed if RAW.search(t["errorMessage"])}
    assert not raw, f"{len(raw)} of {len(failed)} failed checks return the provider's raw answer: {dict(list(raw.items())[:2])}"

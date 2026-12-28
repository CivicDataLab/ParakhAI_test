"""A new evaluation records the judge chosen in the admin, step by step (ParakhAI-Backend#173).

Before #173 every evaluation got judgeConfig {"model": "deepseek-v4-pro"} and judgeModel
"deepseek-v4-pro". Since then it copies the admin's Judge settings: a model for each of
extract, verdict and reason, and one or three votes. judgeModel names those models.
The models are admin-managed, so only the shape and the name are asserted, never a model.
"""

import pytest

from tests.data.test_data import TestGraphQL, first_org_model_id

pytestmark = [pytest.mark.api, pytest.mark.auth, pytest.mark.regression, pytest.mark.regression_write]

STEPS = ("extract", "verdict", "reason")  # JudgeSettings.STEPS, the order judge_name() follows
_JUDGE_Q = "query($id: ID!){ audit(auditId:$id){ id judgeModel judgeConfig } }"


def assert_admin_chosen_judge(audit: dict) -> None:
    config, name = audit.get("judgeConfig") or {}, audit.get("judgeModel")
    steps = config.get("steps")
    assert steps, (
        f"audit {audit.get('id')} has judgeConfig {config}, not a model per step. Either the judge "
        "is back to the fixed one from before #173, or an admin chose DeepSeek V4 Pro for every step with three votes."
    )
    assert set(steps) == set(STEPS), f"judge steps {sorted(steps)}, expected {sorted(STEPS)}"
    for step in STEPS:
        assert steps[step].get("provider") and steps[step].get("model"), f"{step} has no provider/model: {steps[step]}"
    assert config.get("votes") in (1, 3), f"votes {config.get('votes')!r}, expected 1 or 3"
    expected = " + ".join(dict.fromkeys(steps[s]["model"].split("/")[-1] for s in STEPS))[:100]
    assert name == expected, f"judgeModel {name!r} doesn't name the judge's models, expected {expected!r}"
    leaked = [k for s in STEPS for k in steps[s] if any(w in k.lower() for w in ("key", "secret", "token"))]
    assert not leaked, f"judgeConfig exposes credential-like fields through the API: {leaked}"


def test_new_evaluation_records_the_admin_chosen_judge(
    authenticated_graphql_client, sandbox_org, cleanup_evaluation
):
    client = authenticated_graphql_client
    model_id = first_org_model_id(client)
    if not model_id:
        pytest.skip("No non-Opus org model available")
    created = client(TestGraphQL.MUTATION_CREATE_BLANK_AUDIT, variables={"input": {"modelId": model_id}}, method="POST")
    audit_id = str((((created.get("data") or {}).get("createBlankAudit") or {}).get("audit") or {}).get("id") or "")
    assert audit_id, created
    cleanup_evaluation.append(audit_id)

    result = client(_JUDGE_Q, variables={"id": audit_id})
    assert not result.get("errors"), result["errors"]
    assert_admin_chosen_judge(result["data"]["audit"])

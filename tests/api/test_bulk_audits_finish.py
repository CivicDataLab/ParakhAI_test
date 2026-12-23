"""Bulk evaluations finish instead of stalling in IN_PROGRESS (ParakhAI-Backend#134).

Before the fix (b902a95, deployed 2026-12-15) a judge step whose retries ran out stayed
RUNNING and its run never left IN_PROGRESS. Runs started since then must reach a final
or review status; one that has sat in IN_PROGRESS for hours is the old stall.
"""

import datetime as dt

import pytest

pytestmark = [pytest.mark.api, pytest.mark.auth, pytest.mark.regression]

FIX_DEPLOYED = "2026-12-15T12:00:00"  # runs created before this may still be stuck from the old bug
STALLED_AFTER = dt.timedelta(hours=2)

IN_PROGRESS_BULK = """
    query($filters: [FilterSpec!], $sortOptions: [SortSpec!]) {
      audits(limit: 100, filters: $filters, sortOptions: $sortOptions) {
        data { id evaluationMode createdAt updatedAt }
      }
    }
"""


def test_no_bulk_run_since_the_fix_is_stalled_in_progress(authenticated_graphql_client):
    result = authenticated_graphql_client(IN_PROGRESS_BULK, variables={
        "filters": [{"field": "status", "condition": "exact", "value": "IN_PROGRESS"}],
        "sortOptions": [{"field": "created_at", "direction": "desc"}],
    })
    assert not result.get("errors"), f"audits query errored: {result.get('errors')}"
    now = dt.datetime.now(dt.timezone.utc)

    def _at(value):
        return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))

    stalled = [
        f"audit {a['id']} (created {a['createdAt'][:16]}, idle {(now - _at(a['updatedAt'])) // dt.timedelta(minutes=1)} min)"
        for a in result["data"]["audits"]["data"]
        if (a.get("evaluationMode") or "").upper() != "PLAYGROUND"
        and a["createdAt"] >= FIX_DEPLOYED
        and now - _at(a["updatedAt"]) > STALLED_AFTER
    ]
    assert not stalled, f"bulk runs stuck in IN_PROGRESS for over {STALLED_AFTER}: {stalled}"

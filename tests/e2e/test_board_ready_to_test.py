"""
E2E coverage for board cards that sat in "Ready to test" (ParakhAI board 43).
"""

import json
from collections import Counter

import pytest
from playwright.sync_api import Page

from pages.models_page import ModelsPage
from utils.config import Config

pytestmark = [pytest.mark.e2e, pytest.mark.regression, pytest.mark.auth]


def test_331_edit_model_asks_before_redirecting_to_civicdataspace(authenticated_page_fast: Page):
    """ParakhAI-frontend#331: Edit model on the model detail page redirects to CDS via a dialog."""
    page = authenticated_page_fast
    ModelsPage(page).go_to_model_detail()
    page.get_by_role("button", name="Edit model").click()
    dialog = page.get_by_text("redirected to CivicDataSpace to edit this model")
    dialog.wait_for(timeout=10_000)
    assert page.get_by_role("button", name="Yes, continue").is_visible()
    assert "/dashboard/ai-maker" in page.url, "navigated away before confirmation"


def test_227_evaluation_detail_fires_each_graphql_query_once(
    authenticated_page_fast: Page, completed_eval_id: int
):
    """ParakhAI-frontend#227: no redundant queries on the evaluation detail page."""
    page = authenticated_page_fast
    ops: list[str] = []

    def _on(req):
        if "graphql" in req.url and req.method == "POST" and req.post_data:
            try:
                ops.append(json.loads(req.post_data).get("operationName") or "anonymous")
            except ValueError:
                pass

    page.on("request", _on)
    page.goto(Config.url(f"/dashboard/ai-maker/1/evaluations/{completed_eval_id}"))
    page.get_by_text("Loading", exact=False).first.wait_for(state="detached", timeout=60_000)
    page.wait_for_timeout(3000)
    dupes = {k: v for k, v in Counter(ops).items() if v > 1}
    assert not dupes, f"repeated GraphQL operations: {dupes}"
    assert "GetManualTestCases" not in ops and "GetAuditTests" not in ops, ops


@pytest.mark.xfail(
    reason="ParakhAI-frontend#297: evaluator Assigned Models shows the internal model slug "
    "(new-model-<ts>) instead of the display name (app_bugs #48)",
    strict=False,
)
def test_297_evaluator_assigned_models_show_display_name(authenticated_page_u2: Page):
    page = authenticated_page_u2
    page.goto(Config.url("/dashboard/auditor/assignments"))
    rows = page.locator("table tbody tr")
    rows.first.wait_for(timeout=Config.TIMEOUT)
    models = [rows.nth(i).locator("td").first.inner_text().strip() for i in range(min(rows.count(), 10))]
    assert models, "no assignments listed for the second user"
    slugs = [m for m in models if m.startswith("new-model-")]
    assert not slugs, f"internal slugs shown as model names: {slugs}"

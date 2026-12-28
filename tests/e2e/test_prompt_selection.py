"""
Prompt selection and "Edit and run again" in the browser (ParakhAI-frontend#499,
on top of ParakhAI-Backend#171).

- A prompt typed with "Add your own prompt" is counted, saved to the draft as a
  picked prompt (no library), and still there after a reload.
- A failed evaluation says what went wrong in the backend's words, and
  "Edit and run again" opens the same evaluation as a draft.

The drafts are set up through the API, so the metric menu (#500) is not in the
way. Each test skips only when the page is positively the one from before #499,
never because the new page is missing.
"""

import re
import uuid

import pytest

from pages.evaluation_detail_page import EvaluationDetailPage
from pages.new_evaluation_page import NewEvaluationPage
from tests.data.prompt_selection import fail_with_missing_library, get_audit, new_bulk_draft

pytestmark = [pytest.mark.e2e, pytest.mark.regression, pytest.mark.regression_write, pytest.mark.auth]

BEFORE_499 = "This frontend is from before ParakhAI-frontend#499"


@pytest.fixture
def draft(authenticated_graphql_client, sandbox_org, cleanup_evaluation):
    return new_bulk_draft(authenticated_graphql_client, cleanup_evaluation)


def test_own_prompt_is_counted_saved_and_kept(authenticated_page, authenticated_graphql_client, draft):
    wizard = NewEvaluationPage(authenticated_page).go_to_draft(draft)
    assert wizard.wait_for_wizard_loaded(), "Draft wizard never loaded"
    if wizard.shows_prompt_sources_before_499():
        pytest.skip(BEFORE_499)

    assert wizard.can_add_own_prompt(), "No 'Add your own prompt' under Selected prompts"
    prompt = f"Typed in the browser {uuid.uuid4().hex[:8]}: name one crop grown in Kerala."
    wizard.add_own_prompt_to_selection(prompt, "Rice")
    assert re.match(r"1 of \d+ prompts selected", wizard.get_prompts_selected_count())
    wizard.wait_for_selection_saved()

    picks = get_audit(authenticated_graphql_client, draft)["pickedPrompts"]
    assert [(p["datasetId"], p["testInput"], p["expectedOutput"]) for p in picks] == [(None, prompt, "Rice")], picks

    wizard.go_to_draft(draft)
    assert wizard.wait_for_wizard_loaded()
    assert prompt in wizard.get_selected_prompts_text()


def test_failed_run_explains_itself_and_reopens(authenticated_page, authenticated_graphql_client, draft):
    client = authenticated_graphql_client
    audit = fail_with_missing_library(client, draft, str(uuid.uuid4()))
    assert audit["status"] == "FAILED", f"Run with a missing library ended {audit['status']}"
    why = audit["failedRuns"][-1]["why"]

    detail = EvaluationDetailPage(authenticated_page).go_to_evaluation_detail(draft)
    if detail.shows_failed_banner_before_499():
        pytest.skip(BEFORE_499)
    shown = detail.get_failure_explanation()
    assert "What you can do" in shown and why in shown, shown

    assert detail.is_edit_and_run_again_visible()
    detail.click_edit_and_run_again()
    authenticated_page.wait_for_url(f"**/evaluations/new?auditId={draft}**", timeout=60_000)
    assert get_audit(client, draft)["status"] == "DRAFT"

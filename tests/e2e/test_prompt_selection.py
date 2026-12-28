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
from tests.data.prompt_selection import (
    fail_with_missing_library,
    find_listable_library,
    get_audit,
    new_bulk_draft,
)

pytestmark = [pytest.mark.e2e, pytest.mark.regression, pytest.mark.regression_write, pytest.mark.auth]

BEFORE_499 = "This frontend is from before ParakhAI-frontend#499"


FIRST_PROMPTS = 20  # a library ticked but not opened starts with its first 20 prompts


@pytest.fixture
def draft(authenticated_graphql_client, sandbox_org, cleanup_evaluation):
    return new_bulk_draft(authenticated_graphql_client, cleanup_evaluation)


@pytest.fixture
def wizard(authenticated_page, draft):
    """The draft open in the wizard; skips before anything runs when the page predates #499."""
    page = NewEvaluationPage(authenticated_page).go_to_draft(draft)
    assert page.wait_for_wizard_loaded(), "Draft wizard never loaded"
    if page.shows_prompt_sources_before_499():
        pytest.skip(BEFORE_499)
    return page


def test_own_prompt_is_counted_saved_and_kept(wizard, authenticated_graphql_client, draft):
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


def test_ticked_library_starts_with_its_first_prompts(wizard, authenticated_graphql_client, draft):
    client = authenticated_graphql_client
    library = find_listable_library(client)
    wizard.tick_prompt_library(library["title"])
    wizard.wait_for_selection_saved()

    audit = get_audit(client, draft)
    expected = [row["rowKey"] for row in library["items"][:FIRST_PROMPTS]]
    assert audit["testDatasetIds"] == [library["id"]], audit["testDatasetIds"]
    picks = audit["pickedPrompts"]
    assert [p["rowKey"] for p in picks] == expected, f"{len(picks)} picked, {len(expected)} expected"
    assert {(p["datasetId"], p["method"], p["edited"]) for p in picks} == {(library["id"], "FIRST", False)}
    assert wizard.get_prompts_selected_count().startswith(f"{len(expected)} of ")


def test_failed_run_explains_itself_and_reopens(wizard, authenticated_page, authenticated_graphql_client, draft):
    client = authenticated_graphql_client
    audit = fail_with_missing_library(client, draft, str(uuid.uuid4()))
    assert audit["status"] == "FAILED", f"Run with a missing library ended {audit['status']}"
    why = audit["failedRuns"][-1]["why"]

    detail = EvaluationDetailPage(authenticated_page).go_to_evaluation_detail(draft)
    shown = detail.get_failure_explanation()
    assert "What you can do" in shown and why in shown, f"No failure explanation with {why!r} on the page: {shown!r}"

    assert detail.is_edit_and_run_again_visible()
    detail.click_edit_and_run_again()
    authenticated_page.wait_for_url(f"**/evaluations/new?auditId={draft}**", timeout=60_000)
    assert get_audit(client, draft)["status"] == "DRAFT"


def _overlap(a, b) -> bool:
    return a["x"] < b["x"] + b["width"] and b["x"] < a["x"] + a["width"] and \
        a["y"] < b["y"] + b["height"] and b["y"] < a["y"] + a["height"]


@pytest.mark.parametrize("width", [1440, 375], ids=["desktop", "phone"])
def test_download_and_add_buttons_sit_side_by_side(wizard, authenticated_page, width):
    """ParakhAI-frontend#502: the two buttons are the same size and never touch; side by side on a computer."""
    authenticated_page.set_viewport_size({"width": width, "height": 900})
    assert wizard.selected_prompts_buttons()["download"] is None, "Download CSV shows with no prompt selected"

    wizard.add_own_prompt_to_selection(f"Layout check {uuid.uuid4().hex[:8]}: name a river in Assam.")
    wizard.wait_for_selection_saved()
    boxes = wizard.selected_prompts_buttons()
    download, add = boxes["download"], boxes["add"]
    assert download and add, boxes
    assert abs(download["height"] - add["height"]) <= 1, f"Different heights: {boxes}"
    assert not _overlap(download, add), f"The buttons touch: {boxes}"
    if width >= 1024:
        assert abs(download["y"] - add["y"]) <= 1, f"Not on one row: {boxes}"
        assert download["x"] + download["width"] < add["x"], f"Download not left of Add, or no gap: {boxes}"

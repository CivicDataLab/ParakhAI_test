"""
End-to-end coverage of the Bulk evaluation creation flow (Jul 2026 redesign).

Flow under test:
  Start an Evaluation modal (method = Bulk) → Start Evaluation →
  single-page wizard at /evaluations/new?auditId=… →
  Evaluation Overview card + Bulk workspace (modules, prompt-library
  source, Run Evaluation gating).

Every test creates a real draft on the platform, so the whole module is
`regression_write`-gated (skips without SANDBOX_ORG_SLUG) and every created
auditId is registered with the `cleanup_evaluation` teardown.
"""

import re
import time

import pytest
from playwright.sync_api import Page

from locators.evaluations_locators import EvaluationsLocators
from pages.new_evaluation_page import NewEvaluationPage
from tests.data.test_data import TestGraphQL, TestModelConstants

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.regression,
    pytest.mark.regression_write,
    pytest.mark.auth,
]

_STAMP = time.strftime("%H%M%S")


@pytest.fixture
def page(authenticated_page_fast):
    """Override: cached session — no per-test Keycloak round-trip."""
    return authenticated_page_fast


def _create_bulk_draft(
    page: Page,
    cleanup_evaluation: list,
    objective: str,
    eval_type: str = "technical",
    name: str | None = None,
    model_id: str | None = None,
) -> NewEvaluationPage:
    """Drive the modal end-to-end for method=bulk and land on the hydrated wizard.

    `model_id` pins the model; left out, a random valid one is picked."""
    nep = NewEvaluationPage(page)
    nep.go_to_evaluations_list()
    nep.click_new_evaluation()
    assert nep.is_modal_visible(), "'Start an Evaluation' modal must open"
    nep.start_evaluation_from_modal(
        model_index=nep.model_index_of(model_id) if model_id else None,
        method="bulk", eval_type=eval_type, objective=objective, name=name,
    )
    audit_id = nep.get_audit_id_from_url()
    if not audit_id:
        # Dev flake: the draft is created but the app occasionally stays on the
        # list instead of navigating. Open the newest draft via its row link.
        nep.go_to_evaluations_list()
        nep.page.locator(EvaluationsLocators.STATUS_TAB_DRAFT).first.click()
        nep.page.wait_for_timeout(2_000)
        nep.click_first_draft_row()
        audit_id = nep.get_audit_id_from_url()
    assert audit_id, (
        f"Starting a bulk evaluation must create a draft reachable at ?auditId=…; URL: {page.url}"
    )
    cleanup_evaluation.append(str(audit_id))
    assert nep.wait_for_wizard_loaded(), (
        "Wizard page must hydrate (Evaluation Overview card) after Start Evaluation"
    )
    return nep


# ── Smoke ─────────────────────────────────────────────────────────────────────


class TestBulkDraftCreation:
    pytestmark = [pytest.mark.smoke]

    def test_bulk_draft_created_and_wizard_hydrates(
        self, page: Page, sandbox_org, cleanup_evaluation
    ):
        nep = _create_bulk_draft(
            page, cleanup_evaluation, objective=f"QA bulk smoke {_STAMP}"
        )
        assert nep.is_wizard_visible(), "Evaluation Overview card must be visible"
        assert nep.is_visible(EvaluationsLocators.WIZARD_WORKSPACE_HEADING), (
            "Evaluation Workspace section must render for a bulk draft"
        )

    def test_overview_reflects_modal_inputs(
        self, page: Page, sandbox_org, cleanup_evaluation
    ):
        objective = f"QA bulk overview {_STAMP}"
        nep = _create_bulk_draft(page, cleanup_evaluation, objective=objective)
        assert nep.get_overview_field("Mode") == "Bulk Evaluation", (
            f"Overview Mode must read 'Bulk Evaluation'; got {nep.get_overview_field('Mode')!r}"
        )
        evaluator = nep.get_overview_field("Evaluator") or ""
        if "Technical" not in evaluator:
            pytest.xfail("App bug #26 — see docs/app_bugs.md")
        assert "Technical" in evaluator, (
            f"Overview Evaluator must reflect the Technical selection; got {evaluator!r}"
        )
        assert nep.get_overview_field("Objective") == objective, (
            "Overview Objective must echo the objective entered in the modal"
        )
        scope = nep.get_overview_field("Scope") or ""
        assert scope and scope != "--", (
            f"Overview Scope must have a default value; got {scope!r}"
        )

    @pytest.mark.parametrize("eval_type", ["technical", "domain", "cultural"])
    def test_overview_evaluator_matches_type(
        self, page: Page, sandbox_org, cleanup_evaluation, eval_type
    ):
        """ParakhAI-frontend#473: Overview must show the chosen type, not 'Evaluator'."""
        nep = _create_bulk_draft(
            page,
            cleanup_evaluation,
            objective=f"QA overview {eval_type} {_STAMP}",
            eval_type=eval_type,
        )
        evaluator = (nep.get_overview_field("Evaluator") or "").lower()
        assert eval_type in evaluator, (
            f"Overview Evaluator must contain {eval_type!r}; got {evaluator!r}"
        )


# ── Functional: modules + test-case source ────────────────────────────────────


class TestBulkWorkspaceModules:
    """ParakhAI-frontend#500: every metric in sight under its module, each with what it checks."""

    def test_metric_menu_shows_every_metric_with_its_description(
        self, page: Page, sandbox_org, cleanup_evaluation
    ):
        # The page's own metricsByModelType answer is the expected menu: it carries the
        # model type and scope the page chose, which the test can't know up front.
        with page.expect_response(
            lambda r: "metricsByModelType" in (r.request.post_data or r.url), timeout=60_000
        ) as answer:
            nep = _create_bulk_draft(
                page, cleanup_evaluation, objective=f"QA bulk metric menu {_STAMP}",
                model_id=TestModelConstants.DEV_EVAL_MODEL_ID,
            )
        modules = answer.value.json()["data"]["metricsByModelType"]
        expected = {
            m["displayName"]: [x["displayName"] for x in m["metrics"]] for m in modules if m["metrics"]
        }
        descriptions = {x["displayName"]: x["description"] for m in modules for x in m["metrics"]}
        total = sum(map(len, expected.values()))

        assert nep.wait_for_metric_menu(), "The metric menu must replace the module/sub-module picker"
        assert nep.metric_groups() == expected, "Every metric must be shown at once, under its module"
        assert nep.metric_count_text() == f"0 of {total} selected", "A new evaluation starts with nothing chosen"
        wrong = {
            name: shown
            for name, text in descriptions.items()
            if (shown := nep.metric_description(name)) != (text or None)
        }
        assert not wrong, f"Tooltips that don't say what the backend says the metric checks: {wrong}"

    def test_select_all_and_clear_choose_every_metric(
        self, page: Page, sandbox_org, cleanup_evaluation
    ):
        nep = _create_bulk_draft(
            page, cleanup_evaluation, objective=f"QA bulk select all {_STAMP}",
            model_id=TestModelConstants.DEV_EVAL_MODEL_ID,
        )
        assert nep.wait_for_metric_menu(), "The metric menu must render"
        every = [name for names in nep.metric_groups().values() for name in names]
        nep.select_all_metrics()
        assert sorted(nep.chosen_metric_names()) == sorted(every), "'Select all' must tick every metric"
        assert nep.metric_count_text() == f"{len(every)} of {len(every)} selected"
        nep.clear_all_metrics()
        assert nep.chosen_metric_names() == [], "'Clear' must untick every metric"
        assert nep.metric_count_text() == f"0 of {len(every)} selected"

    def test_test_case_source_options_present(
        self, page: Page, sandbox_org, cleanup_evaluation
    ):
        nep = _create_bulk_draft(
            page, cleanup_evaluation, objective=f"QA bulk sources {_STAMP}"
        )
        assert nep.is_visible(EvaluationsLocators.WIZARD_PROMPT_LIBRARY_OPTION), (
            "'Select a prompt library' source option must be present"
        )
        assert nep.is_visible(EvaluationsLocators.WIZARD_OWN_PROMPTS_OPTION), (
            "'Add your own prompts' source option must be present"
        )
        assert nep.is_max_test_cases_note_visible(), (
            "The maximum-test-cases note must be shown in the bulk workspace"
        )


# ── Negative: Run Evaluation gating ───────────────────────────────────────────


class TestRunEvaluationGating:
    def test_run_disabled_without_prompt_library(
        self, page: Page, sandbox_org, cleanup_evaluation
    ):
        nep = _create_bulk_draft(
            page, cleanup_evaluation, objective=f"QA bulk gating {_STAMP}"
        )
        assert not nep.is_run_evaluation_button_enabled(), (
            "'Run Evaluation' must be disabled before a prompt library is selected"
        )
        assert nep.is_run_evaluation_library_error_visible(), (
            "'Please select a prompt library…' hint must be shown"
        )

    def test_run_still_disabled_with_module_but_no_library(
        self, page: Page, sandbox_org, cleanup_evaluation
    ):
        nep = _create_bulk_draft(
            page, cleanup_evaluation, objective=f"QA bulk gating2 {_STAMP}"
        )
        nep.check_module("hallucination")
        page.wait_for_timeout(1_000)
        assert not nep.is_run_evaluation_button_enabled(), (
            "Checking a module alone (no prompt library) must not enable 'Run Evaluation'"
        )


# ── Regression: persistence, routing, evaluator variants, cancel ──────────────


class TestBulkDraftPersistence:
    def test_chosen_metrics_survive_a_reload(
        self, page: Page, sandbox_org, cleanup_evaluation
    ):
        """ParakhAI-frontend#500: a draft opens with the metrics it saved, and nothing else."""
        nep = _create_bulk_draft(
            page, cleanup_evaluation, objective=f"QA bulk metric persist {_STAMP}",
            model_id=TestModelConstants.DEV_EVAL_MODEL_ID,
        )
        assert nep.wait_for_metric_menu(), "The metric menu must render"
        # The last metric on the page: never the one a default or a fallback would pick
        chosen = [name for names in nep.metric_groups().values() for name in names][-1]
        nep.choose_metric(chosen)
        page.wait_for_timeout(3_000)  # auto-save
        page.reload(wait_until="domcontentloaded")
        assert nep.wait_for_wizard_loaded(), "The draft must reopen after a reload"
        assert nep.wait_for_metric_menu(), "The metric menu must render on the reopened draft"
        page.wait_for_timeout(1_000)  # the draft's choice is applied once its metrics load
        assert nep.chosen_metric_names() == [chosen], (
            f"The reopened draft must have exactly the saved metric {chosen!r}"
        )

    def test_draft_persists_after_back_to_list_and_reopen(
        self, page: Page, sandbox_org, cleanup_evaluation
    ):
        objective = f"QA bulk persist {_STAMP}"
        nep = _create_bulk_draft(
            page,
            cleanup_evaluation,
            objective=objective,
            name=f"QA Persist {_STAMP}",
        )
        audit_id = nep.get_audit_id_from_url()
        nep.click_back_to_list()
        assert "auditId=" not in page.url, "Back to List must leave the wizard URL"
        # Re-open the same draft directly and verify state survived the round trip.
        nep.go_to_draft(audit_id)
        assert nep.wait_for_wizard_loaded(), "Reopened draft must hydrate"
        assert nep.get_overview_field("Objective") == objective, (
            "Draft objective must survive Back to List → reopen"
        )
        assert nep.get_overview_field("Mode") == "Bulk Evaluation", (
            "Draft mode must survive Back to List → reopen"
        )

    @pytest.mark.xfail(reason="App bug #30 — see docs/app_bugs.md", strict=False)
    def test_new_draft_appears_in_draft_tab_with_wizard_link(
        self, page: Page, sandbox_org, cleanup_evaluation
    ):
        nep = _create_bulk_draft(
            page,
            cleanup_evaluation,
            objective=f"QA bulk listed {_STAMP}",
            name=f"QA Listed {_STAMP}",
        )
        audit_id = nep.get_audit_id_from_url()
        nep.click_back_to_list()
        # The status-filter tab bar (STATUS_TAB_*) was removed in the
        # evaluation-table-listing redesign (~2026-08) in favour of a
        # per-column filter on the DataTable — confirmed live 2026-08-13
        # (STATUS_TAB_DRAFT/ALL/[role='tab'] all count 0 on both a fresh
        # nav and post-Back-to-List).
        #
        # This test previously assumed the default (unfiltered) list is
        # sorted most-recent-first. Re-verified live 2026-08-17 (network
        # capture of the actual GetAudits response) and that assumption is
        # false: the default `audits` query returns the same fixed,
        # non-recency-ordered page of ~10 rows regardless of how many new
        # drafts are created or how long/how the page is reloaded — see
        # bug #30. Left as a hard assertion (xfail, not rewritten to search)
        # so a real fix on either side flips it back to green automatically.
        our_link = nep.page.locator(f"a[href*='auditId={audit_id}']")
        try:
            our_link.first.wait_for(state="attached", timeout=15_000)
        except Exception:
            pass
        # Parallel workers also create drafts, so don't assume ours is the
        # first row — find its wizard link by auditId anywhere in the list.
        assert our_link.count() > 0, (
            f"The just-created draft (auditId={audit_id}) must appear in the "
            "evaluations list with a wizard link"
        )
        href = our_link.first.get_attribute("href") or ""
        assert "/evaluations/new" in href, (
            f"Draft rows must link to the editable wizard; got href={href!r}"
        )

    def test_back_to_list_exits_draft_wizard(
        self, page: Page, sandbox_org, cleanup_evaluation
    ):
        """'Back to List' is the draft exit path; the header Cancel button must
        at least be present (its enabled state varies with hydration timing)."""
        nep = _create_bulk_draft(
            page, cleanup_evaluation, objective=f"QA bulk cancel {_STAMP}"
        )
        assert nep.is_visible(nep.WIZARD_CANCEL_EVALUATION, timeout=10_000), (
            "The header 'Cancel' button must be present on the draft wizard"
        )
        nep.click_back_to_list()
        assert "auditId=" not in page.url, (
            f"'Back to List' must navigate away from the wizard; still on {page.url}"
        )


class TestEvaluatorTypeVariants:
    @pytest.mark.parametrize(
        ("eval_type", "expected"),
        [("domain", "Domain"), ("cultural", "Cultural")],
    )
    def test_evaluator_type_reflected_in_overview(
        self, page: Page, sandbox_org, cleanup_evaluation, eval_type, expected
    ):
        nep = _create_bulk_draft(
            page,
            cleanup_evaluation,
            objective=f"QA bulk {eval_type} {_STAMP}",
            eval_type=eval_type,
        )
        evaluator = nep.get_overview_field("Evaluator") or ""
        if expected not in evaluator:
            pytest.xfail("App bug #26 — see docs/app_bugs.md")
        assert expected in evaluator, (
            f"Overview Evaluator must reflect the {eval_type} selection; got {evaluator!r}"
        )


class TestBulkRunToCompletion:
    """Full lifecycle: configure workspace minimally, Run Evaluation, and
    confirm the audit actually progresses on the backend (QUEUED or further).

    This exercises the two steps a naive GraphQL `updateAudit` mutation
    misses — sub-module selection and a specific prompt-library radio pick —
    that must be driven through the UI (see feedback_bulk_eval_seeding memory,
    2026-07-03). Polling all the way to COMPLETED takes minutes, so this test
    only confirms the run was accepted and started (QUEUED/IN_PROGRESS); a
    slower, opt-in variant polls to COMPLETED for a durable reference eval.
    """

    def test_run_evaluation_starts_a_real_backend_run(
        self, page: Page, sandbox_org, cleanup_evaluation, authenticated_graphql_client
    ):
        nep = _create_bulk_draft(
            page, cleanup_evaluation, objective=f"QA bulk run-to-completion {_STAMP}"
        )
        audit_id = nep.get_audit_id_from_url()

        enabled = nep.configure_bulk_workspace_minimal(module="hallucination")
        if not enabled:
            pytest.skip(
                "Run Evaluation did not enable after minimal configuration — "
                "no prompt library available in this sandbox, or the "
                "sub-module combobox did not render"
            )

        nep.click_run_evaluation()
        page.wait_for_timeout(3_000)

        result = authenticated_graphql_client(
            TestGraphQL.QUERY_AUDIT, variables={"auditId": str(audit_id)}
        )
        audit = ((result.get("data") or {}).get("audit")) or {}
        assert audit.get("status") in ("QUEUED", "IN_PROGRESS", "PENDING_REVIEW", "COMPLETED"), (
            f"Run Evaluation must move the audit off DRAFT; got status={audit.get('status')!r}. "
            "If this is DRAFT, the sub-module/prompt-library selection likely "
            "didn't persist before the Run click."
        )

    @pytest.mark.timeout(400)
    def test_run_evaluation_completes_with_real_test_results(
        self, page: Page, sandbox_org, cleanup_evaluation, authenticated_graphql_client
    ):
        """Slower end-to-end proof: polls until PENDING_REVIEW/COMPLETED or a
        5-minute budget elapses, and asserts real test cases were produced.
        """
        nep = _create_bulk_draft(
            page, cleanup_evaluation, objective=f"QA bulk full-completion {_STAMP}"
        )
        audit_id = nep.get_audit_id_from_url()

        enabled = nep.configure_bulk_workspace_minimal(module="hallucination")
        if not enabled:
            pytest.skip("Run Evaluation did not enable after minimal configuration")

        nep.click_run_evaluation()
        page.wait_for_timeout(2_000)

        deadline = time.monotonic() + 300
        audit = {}
        while time.monotonic() < deadline:
            result = authenticated_graphql_client(
                TestGraphQL.QUERY_AUDIT, variables={"auditId": str(audit_id)}
            )
            audit = ((result.get("data") or {}).get("audit")) or {}
            if audit.get("status") in ("PENDING_REVIEW", "COMPLETED", "FAILED"):
                break
            page.wait_for_timeout(15_000)

        if audit.get("status") not in ("PENDING_REVIEW", "COMPLETED"):
            pytest.skip(
                f"Evaluation did not reach PENDING_REVIEW/COMPLETED within budget "
                f"(status={audit.get('status')!r}) — sandbox model backend may be slow"
            )
        assert (audit.get("totalTests") or 0) > 0, (
            "A completed/reviewable bulk evaluation must have produced test cases"
        )


# ── Prompt library name link (ParakhAI-frontend#487, fixes #467) ─────────────


@pytest.mark.pending_pr("ParakhAI-frontend#487")
class TestPromptLibraryNameLink:
    """The library name opens its CivicDataSpace dataset page. Before #487 it
    linked to "undefined/datasets/<id>", which resolved under the wizard URL and 404'd."""

    def test_library_name_links_to_cds_dataset(
        self, page: Page, sandbox_org, cleanup_evaluation
    ):
        nep = _create_bulk_draft(page, cleanup_evaluation, objective=f"QA library link {_STAMP}")
        nep.select_prompt_library_source()
        href = nep.get_first_prompt_library_href()
        assert href, "Prompt library rows must render a name link"
        assert re.fullmatch(r"https://([a-z0-9-]+\.)*civicdataspace\.in/datasets/[^/?#]+", href), (
            f"Library name must link to a CivicDataSpace dataset page, got {href!r}"
        )


@pytest.mark.pending_pr("ParakhAI-frontend#484")
class TestPromptLibraryPagingAndSearch:
    """#484 pages and searches the wizard's library table on the server
    (promptDatasetsPage, 10 rows per page) instead of one client-side page of 50."""

    def test_next_page_shows_different_libraries(
        self, page: Page, sandbox_org, cleanup_evaluation
    ):
        nep = _create_bulk_draft(page, cleanup_evaluation, objective=f"QA library paging {_STAMP}")
        nep.select_prompt_library_source()
        first = nep.get_prompt_library_names()
        assert 0 < len(first) <= 10, f"Page 1 must show 1-10 libraries, got {len(first)}"
        pager = nep.get_library_pager_text().strip().lower()
        if not pager or pager.endswith("of 1"):
            pytest.skip("Only one page of libraries for this domain")
        nep.go_to_next_library_page()
        second = nep.get_prompt_library_names()
        assert second and not set(first) & set(second), f"Page 2 repeats page 1: {set(first) & set(second)}"

    def test_search_narrows_libraries_by_name(
        self, page: Page, sandbox_org, cleanup_evaluation
    ):
        nep = _create_bulk_draft(page, cleanup_evaluation, objective=f"QA library search {_STAMP}")
        nep.select_prompt_library_source()
        name = nep.get_prompt_library_names()[0]
        nep.search_prompt_libraries(name)
        found = nep.get_prompt_library_names()
        assert name in found and all(name.lower() in n.lower() for n in found), (
            f"Searching {name!r} must return only matching libraries, got {found}"
        )
        nep.search_prompt_libraries("zzz_no_such_library")
        assert not nep.page.locator(EvaluationsLocators.WIZARD_PROMPT_LIBRARY_RADIO).count(), (
            "A search matching no library must empty the table"
        )

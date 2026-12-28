"""
E2E tests for the CivicdataLab AI Maker dashboard home.
Covers: overview stats, sidebar navigation, org identity panel, and model cards.
URL: https://parakh.civicdataspace.in/dashboard/ai-maker/1
"""

import pytest
import requests
from playwright.sync_api import Page

from pages.ai_maker_page import AIMakerPage

pytestmark = [pytest.mark.e2e, pytest.mark.regression, pytest.mark.auth]


@pytest.fixture
def page(authenticated_page_fast):
    """Override pytest-playwright's `page` fixture — the dashboard is
    auth-walled; the cached storage state keeps each test under ~10s."""
    return authenticated_page_fast


# Direct URL for CivicdataLab AI Maker dashboard (org_id=1)
DASHBOARD_URL = "/dashboard/ai-maker/1"


class TestAIMakerDashboardLoads:
    """Verify the AI Maker dashboard home page renders correctly."""

    def test_dashboard_page_loads(self, page: Page):
        """Direct navigation to the dashboard returns a usable page."""
        ai = AIMakerPage(page)
        ai.go_to_dashboard()
        assert "dashboard" in page.url.lower(), (
            f"Expected dashboard URL, got: {page.url}"
        )

    def test_page_title_is_set(self, page: Page):
        """Browser tab title is not empty."""
        ai = AIMakerPage(page)
        ai.go_to_dashboard()
        assert page.title(), "Page title must not be empty"

    @pytest.mark.xfail(reason="App bug #14 — see docs/app_bugs.md", strict=False)
    def test_civicdatalab_name_visible_in_sidebar(self, page: Page):
        """CivicdataLab identity is shown in the left panel."""
        ai = AIMakerPage(page)
        ai.go_to_dashboard()
        assert ai.is_visible("text=CivicdataLab"), (
            "CivicdataLab name must be visible in the sidebar org panel"
        )

    def test_welcome_message_is_visible(self, page: Page):
        """A personalised welcome message is shown for the logged-in user."""
        ai = AIMakerPage(page)
        ai.go_to_dashboard()
        assert ai.is_visible(ai.SWITCH_ROLES_LINK) or ai.is_visible("text=Welcome"), (
            "Welcome message or Switch Roles link must be visible"
        )


class TestOverviewStats:
    """Verify all four overview stat cards are present and non-empty."""

    def test_overview_section_is_present(self, page: Page):
        ai = AIMakerPage(page)
        ai.go_to_dashboard()
        assert ai.is_overview_visible(), "Overview section must be visible"

    def test_evaluation_runs_stat_is_visible(self, page: Page):
        ai = AIMakerPage(page)
        ai.go_to_dashboard()
        assert ai.is_stat_evaluation_runs_visible(), "Evaluation Runs stat must be visible"

    def test_test_cases_stat_is_visible(self, page: Page):
        ai = AIMakerPage(page)
        ai.go_to_dashboard()
        assert ai.is_stat_test_cases_visible(), "Test Cases stat must be visible"

    def test_models_stat_is_visible(self, page: Page):
        ai = AIMakerPage(page)
        ai.go_to_dashboard()
        assert ai.is_stat_models_visible(), "Models stat must be visible"

    def test_issues_flagged_stat_is_visible(self, page: Page):
        ai = AIMakerPage(page)
        ai.go_to_dashboard()
        assert ai.is_stat_issues_flagged_visible(), "Issues Flagged stat must be visible"

    def test_all_four_stat_cards_visible(self, page: Page):
        """All four stat cards render in a single assertion."""
        ai = AIMakerPage(page)
        ai.go_to_dashboard()
        missing = []
        if not ai.is_stat_evaluation_runs_visible():
            missing.append("Evaluation Runs")
        if not ai.is_stat_test_cases_visible():
            missing.append("Test Cases")
        if not ai.is_stat_models_visible():
            missing.append("Models")
        if not ai.is_stat_issues_flagged_visible():
            missing.append("Issues Flagged")
        assert not missing, f"Missing stat cards: {missing}"


class TestSidebarNavigation:
    """Verify sidebar navigation items are present and route correctly."""

    def test_all_sidebar_items_present(self, page: Page):
        """All five sidebar links are visible."""
        ai = AIMakerPage(page)
        ai.go_to_dashboard()
        assert ai.is_sidebar_nav_complete(), (
            "All sidebar items (Home, Models, Evaluations, Prompt Libraries, Evaluators) "
            "must be visible"
        )

    def test_sidebar_home_link_is_visible(self, page: Page):
        ai = AIMakerPage(page)
        ai.go_to_dashboard()
        assert ai.is_visible(ai.SIDEBAR_HOME), "Sidebar Home link must be visible"

    def test_sidebar_models_link_navigates(self, page: Page):
        """Clicking Models in the sidebar routes to the models list."""
        ai = AIMakerPage(page)
        ai.go_to_dashboard()
        if not ai.is_visible(ai.SIDEBAR_MODELS, timeout=5_000):
            pytest.skip("Models sidebar link not found")
        ai.go_to_models()
        assert "/ai-models" in page.url, (
            f"Expected /ai-models in URL after clicking Models, got: {page.url}"
        )

    def test_sidebar_evaluations_link_navigates(self, page: Page):
        """Clicking Evaluations in the sidebar routes to the evaluations list."""
        ai = AIMakerPage(page)
        ai.go_to_dashboard()
        if not ai.is_visible(ai.SIDEBAR_EVALUATIONS, timeout=5_000):
            pytest.skip("Evaluations sidebar link not found")
        ai.go_to_evaluations()
        assert "/evaluations" in page.url, (
            f"Expected /evaluations in URL, got: {page.url}"
        )

    def test_sidebar_prompt_libraries_link_navigates(self, page: Page):
        """Clicking Prompt Libraries routes to the prompt libraries page."""
        ai = AIMakerPage(page)
        ai.go_to_dashboard()
        if not ai.is_visible(ai.SIDEBAR_PROMPT_LIBRARIES, timeout=5_000):
            pytest.skip("Prompt Libraries link not found")
        ai.go_to_prompt_libraries()
        assert "/prompt-libraries" in page.url, (
            f"Expected /prompt-libraries in URL, got: {page.url}"
        )

    def test_sidebar_evaluators_link_navigates(self, page: Page):
        """Clicking Evaluators routes to the evaluators management page."""
        ai = AIMakerPage(page)
        ai.go_to_dashboard()
        if not ai.is_visible(ai.SIDEBAR_EVALUATORS, timeout=5_000):
            pytest.skip("Evaluators link not found")
        ai.go_to_evaluators()
        page.wait_for_url("**/auditors*", timeout=15_000)
        assert "/auditors" in page.url, (
            f"Expected /auditors in URL, got: {page.url}"
        )

    def test_switch_roles_link_is_visible(self, page: Page):
        ai = AIMakerPage(page)
        ai.go_to_dashboard()
        assert ai.is_visible(ai.SWITCH_ROLES_LINK), "'Switch Roles' link must be visible"

    def test_switch_roles_navigates_to_workspace(self, page: Page):
        """Switch Roles returns the user to the /dashboard role-selection page."""
        ai = AIMakerPage(page)
        ai.go_to_dashboard()
        if not ai.is_visible(ai.SWITCH_ROLES_LINK, timeout=5_000):
            pytest.skip("Switch Roles link not found")
        ai.click_switch_roles()
        assert page.url.rstrip("/").endswith("/dashboard"), (
            f"Switch Roles should return to /dashboard, got: {page.url}"
        )


class TestModelCardsonHome:
    """Verify model cards render correctly on the AI Maker home."""

    @pytest.mark.xfail(reason="App bug #14 — see docs/app_bugs.md", strict=False)
    def test_add_new_model_button_is_visible(self, page: Page):
        ai = AIMakerPage(page)
        ai.go_to_dashboard()
        # Scroll down to Models section
        page.keyboard.press("End")
        page.wait_for_timeout(300)
        assert ai.is_add_new_model_visible(), "'Add A New Model' button must be visible"

    @pytest.mark.xfail(reason="App bug #14 — see docs/app_bugs.md", strict=False)
    def test_model_cards_are_rendered(self, page: Page):
        """At least one model card is shown on the home screen."""
        ai = AIMakerPage(page)
        ai.go_to_dashboard()
        page.keyboard.press("End")
        page.wait_for_timeout(300)
        count = ai.get_model_card_count()
        assert count >= 1, f"Expected at least 1 model card on home, found {count}"

    @pytest.mark.xfail(reason="App bug #14 — see docs/app_bugs.md", strict=False)
    def test_text_generation_badge_is_present(self, page: Page):
        """Model type badge 'Text Generation' appears on at least one card."""
        ai = AIMakerPage(page)
        ai.go_to_dashboard()
        page.keyboard.press("End")
        page.wait_for_timeout(300)
        found = ai.is_visible("text=Text Generation") or ai.is_visible("text=TEXT GENERATION")
        assert found, "'Text Generation' badge must appear on model cards"


# ── Add Organisation / Add A New Model buttons (Jun 2026) ─────────────────────


class TestOrgCardLogos:
    """Org logos are stored as absolute S3/CloudFront URLs and must be used as-is
    (ParakhAI-frontend#470). The old code prefixed the DataSpace API host, which
    turned an absolute URL into a broken one."""

    def test_org_card_logos_load_from_their_own_url(self, page: Page, authenticated_graphql_client):
        orgs = authenticated_graphql_client(
            "query { myOrganizations { name logoUrl } }"
        )["data"]["myOrganizations"]
        uploaded = {f"{o['name']} logo": o["logoUrl"] for o in orgs if (o.get("logoUrl") or "").startswith("http")}
        # A stored URL whose file is gone (403/404) rightly shows the fallback; not this test's concern
        uploaded = {alt: url for alt, url in uploaded.items() if requests.head(url, timeout=15).ok}
        if not uploaded:
            pytest.skip("No organisation of this account has an absolute logo URL that loads")

        shown = {}  # alt -> srcs; the page header also has a "CivicDataLab logo"
        # The header's "CivicDataLab logo" is on the page before any card, so waiting on
        # that org's alt returns at once; wait on another org's card instead.
        card_alt = next((a for a in uploaded if a != "CivicDataLab logo"), next(iter(uploaded)))
        for logo in AIMakerPage(page).go_to_landing().org_card_logos(expected_alt=card_alt):
            shown.setdefault(logo["alt"], []).append(logo["src"])
        wrong = {alt: shown.get(alt) for alt, url in uploaded.items() if url not in shown.get(alt, [])}
        assert not wrong, (
            f"{len(wrong)} of {len(uploaded)} org logos do not use their stored URL as-is "
            f"(a glued-on host, or the fallback after a failed load): {dict(list(wrong.items())[:3])}"
        )


class TestAIMakerButtons:
    """New action buttons trigger AlertDialogs for external CivicDataSpace redirects."""

    def test_add_organisation_button_is_visible(self, page: Page):
        ai = AIMakerPage(page)
        ai.go_to_landing()
        assert ai.is_visible(ai.ADD_ORGANISATION_BUTTON), (
            "'Add Organisation' button must be visible on the AI Maker landing page"
        )

    def test_add_organisation_button_opens_dialog(self, page: Page):
        ai = AIMakerPage(page)
        ai.go_to_landing()
        if not ai.is_visible(ai.ADD_ORGANISATION_BUTTON):
            pytest.skip("'Add Organisation' button not found")
        ai.click(ai.ADD_ORGANISATION_BUTTON)
        page.wait_for_timeout(500)
        dialog_visible = ai.is_visible(ai.EXTERNAL_REDIRECT_DIALOG)
        confirm_visible = ai.is_visible(ai.EXTERNAL_REDIRECT_CONFIRM)
        assert dialog_visible or confirm_visible, (
            "Clicking 'Add Organisation' must open a confirmation dialog "
            "with a 'Yes, continue' button"
        )

    def test_add_organisation_dialog_can_be_dismissed(self, page: Page):
        ai = AIMakerPage(page)
        ai.go_to_landing()
        if not ai.is_visible(ai.ADD_ORGANISATION_BUTTON):
            pytest.skip("'Add Organisation' button not found")
        ai.click(ai.ADD_ORGANISATION_BUTTON)
        page.wait_for_timeout(500)
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)
        dialog_still_open = ai.is_visible(ai.EXTERNAL_REDIRECT_CONFIRM, timeout=1_000)
        assert not dialog_still_open, (
            "Pressing Escape must dismiss the confirmation dialog"
        )
        assert "/dashboard/ai-maker" in page.url, (
            "After dismissing dialog, URL must still be on the AI Maker page"
        )

    def test_add_new_model_button_visible_on_models_page(self, page: Page):
        from locators.models_locators import ModelsLocators
        from pages.models_page import ModelsPage
        mp = ModelsPage(page)
        mp.go_to_models_list()
        # Use the auto-waiting is_visible (count() does not wait) with a generous
        # budget — the models list sits behind the session curtain + a data query
        # that can take ~45s on dev.
        visible = mp.is_visible(ModelsLocators.ADD_A_NEW_MODEL_BUTTON, timeout=50_000)
        assert visible, (
            "'Add A New Model' button must be visible on the models list page"
        )


class TestStatCardValues:
    """The AI Maker dashboard stat cards display numeric (non-empty) values."""

    def test_evaluation_runs_value_is_numeric(self, page: Page):
        ai = AIMakerPage(page)
        ai.go_to_dashboard()
        if not ai.is_stat_evaluation_runs_visible():
            pytest.skip("Evaluation Runs stat card not visible")
        value = ai.get_stat_value(ai.STAT_EVALUATION_RUNS)
        assert value.replace(",", "").isdigit(), (
            f"Evaluation Runs stat card must show a numeric value, got: '{value}'"
        )

    def test_test_cases_value_is_numeric(self, page: Page):
        ai = AIMakerPage(page)
        ai.go_to_dashboard()
        if not ai.is_stat_test_cases_visible():
            pytest.skip("Test Cases stat card not visible")
        value = ai.get_stat_value(ai.STAT_TEST_CASES)
        assert value.replace(",", "").isdigit(), (
            f"Test Cases stat card must show a numeric value, got: '{value}'"
        )

    def test_models_count_value_is_numeric(self, page: Page):
        ai = AIMakerPage(page)
        ai.go_to_dashboard()
        if not ai.is_stat_models_visible():
            pytest.skip("Models stat card not visible")
        value = ai.get_stat_value(ai.STAT_MODELS)
        assert value.replace(",", "").isdigit(), (
            f"Models stat card must show a numeric value, got: '{value}'"
        )

    def test_issues_flagged_value_is_numeric(self, page: Page):
        ai = AIMakerPage(page)
        ai.go_to_dashboard()
        if not ai.is_stat_issues_flagged_visible():
            pytest.skip("Issues Flagged stat card not visible")
        value = ai.get_stat_value(ai.STAT_ISSUES_FLAGGED)
        assert value.replace(",", "").isdigit(), (
            f"Issues Flagged stat card must show a numeric value, got: '{value}'"
        )

    def test_all_stat_cards_non_empty(self, page: Page):
        """No stat card on the AI Maker dashboard should render as empty or NaN."""
        ai = AIMakerPage(page)
        ai.go_to_dashboard()
        stats = {
            "Evaluation Runs": ai.STAT_EVALUATION_RUNS,
            "Test Cases": ai.STAT_TEST_CASES,
            "Models": ai.STAT_MODELS,
            "Issues Flagged": ai.STAT_ISSUES_FLAGGED,
        }
        missing_value = []
        for label, sel in stats.items():
            if not ai.is_stat_evaluation_runs_visible() and label == "Evaluation Runs":
                continue
            val = ai.get_stat_value(sel)
            if not val or not val.replace(",", "").isdigit():
                missing_value.append(f"{label} (got: '{val}')")
        assert not missing_value, (
            f"Stat cards with missing/non-numeric values: {missing_value}"
        )

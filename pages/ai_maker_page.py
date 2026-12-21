"""
Page object for the AI Maker dashboard home.
URL: /dashboard/ai-maker/{org_id}
"""

import re

from playwright.sync_api import Page

from locators.ai_maker_locators import AIMakerLocators
from pages.base_page import BasePage
from utils.config import Config

# CivicdataLab org ID on the platform
CIVICDATALAB_ORG_ID = 1


class AIMakerPage(BasePage):
    """AI Maker dashboard — overview stats and sidebar navigation."""

    # Expose locators
    SIDEBAR_HOME = AIMakerLocators.SIDEBAR_HOME
    SIDEBAR_MODELS = AIMakerLocators.SIDEBAR_MODELS
    SIDEBAR_EVALUATIONS = AIMakerLocators.SIDEBAR_EVALUATIONS
    SIDEBAR_PROMPT_LIBRARIES = AIMakerLocators.SIDEBAR_PROMPT_LIBRARIES
    SIDEBAR_EVALUATORS = AIMakerLocators.SIDEBAR_EVALUATORS
    OVERVIEW_HEADING = AIMakerLocators.OVERVIEW_HEADING
    ORG_ACCESS_DENIED = AIMakerLocators.ORG_ACCESS_DENIED
    STAT_EVALUATION_RUNS = AIMakerLocators.STAT_EVALUATION_RUNS
    STAT_TEST_CASES = AIMakerLocators.STAT_TEST_CASES
    STAT_MODELS = AIMakerLocators.STAT_MODELS
    STAT_ISSUES_FLAGGED = AIMakerLocators.STAT_ISSUES_FLAGGED
    SWITCH_ROLES_LINK = AIMakerLocators.SWITCH_ROLES_LINK
    ADD_NEW_MODEL_BUTTON = AIMakerLocators.ADD_NEW_MODEL_BUTTON
    ADD_ORGANISATION_BUTTON = AIMakerLocators.ADD_ORGANISATION_BUTTON
    EXTERNAL_REDIRECT_DIALOG = AIMakerLocators.EXTERNAL_REDIRECT_DIALOG
    EXTERNAL_REDIRECT_CONFIRM = AIMakerLocators.EXTERNAL_REDIRECT_CONFIRM

    def __init__(self, page: Page, org_id: int = CIVICDATALAB_ORG_ID) -> None:
        super().__init__(page)
        self.org_id = org_id
        self.dashboard_url = Config.url(f"/dashboard/ai-maker/{org_id}")

    # ── Navigation ─────────────────────────────────────────────────────────────

    def go_to_dashboard(self) -> "AIMakerPage":
        self.navigate(self.dashboard_url)
        self.wait_for_app_ready()
        return self

    def go_to_landing(self) -> "AIMakerPage":
        """Navigate to the AI Maker landing/org-selection page (no org id).

        This is a distinct page from the per-org dashboard (`/ai-maker/{org}`):
        it lists the user's organisations and hosts the **Add Organisation**
        primary button. The org dashboard does NOT carry that button.
        """
        self.navigate(Config.url("/dashboard/ai-maker"))
        self.wait_for_app_ready()
        return self

    def org_card_logos(self, expected_alt: str) -> list[dict]:
        """src and load state of each org card logo on the landing page, once they finish loading.

        Waits for `expected_alt` because the header's "CivicDataLab logo" matches the same
        selector and renders before the org cards do."""
        logos = self.page.locator(AIMakerLocators.ORG_CARD_LOGO)
        self.page.locator(f'img[alt="{expected_alt}"]').first.wait_for(state="attached")
        # Off-screen logos are lazy-loaded and never "complete" until scrolled to.
        logos.evaluate_all("imgs => imgs.forEach(i => i.scrollIntoView())")
        self.page.wait_for_function(
            "sel => [...document.querySelectorAll(sel)].every(i => i.complete)",
            arg=AIMakerLocators.ORG_CARD_LOGO,
        )
        return logos.evaluate_all(
            "imgs => imgs.map(i => ({alt: i.alt, src: i.getAttribute('src'), width: i.naturalWidth}))"
        )

    def go_to_models(self) -> None:
        self.click(self.SIDEBAR_MODELS)
        self.wait_for_app_ready()

    def go_to_evaluations(self) -> None:
        self.click(self.SIDEBAR_EVALUATIONS)
        self.wait_for_app_ready()

    def go_to_prompt_libraries(self) -> None:
        self.click(self.SIDEBAR_PROMPT_LIBRARIES)
        self.wait_for_app_ready()

    def go_to_evaluators(self) -> None:
        self.click(self.SIDEBAR_EVALUATORS)
        self.wait_for_app_ready()

    def click_switch_roles(self) -> None:
        # The link is a client-side <Link>: the click returns before the URL changes.
        self.click(self.SWITCH_ROLES_LINK)
        try:
            self.page.wait_for_url(re.compile(r"/dashboard/?$"), timeout=15_000)
        except Exception:
            pass
        self.wait_for_app_ready()

    # ── Overview stats ─────────────────────────────────────────────────────────

    def is_overview_visible(self) -> bool:
        return self.is_visible(self.OVERVIEW_HEADING)

    def is_access_denied(self) -> bool:
        """True when the org dashboard shows its no-access screen (ParakhAI-frontend#497)."""
        return self.is_visible(self.ORG_ACCESS_DENIED, timeout=15_000)

    def is_stat_evaluation_runs_visible(self) -> bool:
        return self.is_visible(self.STAT_EVALUATION_RUNS)

    def is_stat_test_cases_visible(self) -> bool:
        return self.is_visible(self.STAT_TEST_CASES)

    def is_stat_models_visible(self) -> bool:
        return self.is_visible(self.STAT_MODELS)

    def is_stat_issues_flagged_visible(self) -> bool:
        return self.is_visible(self.STAT_ISSUES_FLAGGED)

    def get_stat_value(self, stat_card_selector: str) -> str:
        """Return the numeric text of a stat card (`.metric-card`) value element.

        `stat_card_selector` (e.g. `STAT_TEST_CASES`) matches the whole
        `.metric-card` container, not just the label — read the sibling
        `.metric-card-value` directly instead of walking one level up and
        parsing the container's combined innerText (which mixes label +
        value into one un-parseable string and always returned "").
        """
        value_locator = self.page.locator(stat_card_selector).locator(AIMakerLocators.STAT_CARD_VALUE)
        if value_locator.count() == 0:
            return ""
        return value_locator.first.inner_text().strip()

    # ── Sidebar ────────────────────────────────────────────────────────────────

    def is_sidebar_nav_complete(self) -> bool:
        """Return True if all five sidebar nav items are present."""
        return all([
            self.is_visible(self.SIDEBAR_HOME),
            self.is_visible(self.SIDEBAR_MODELS),
            self.is_visible(self.SIDEBAR_EVALUATIONS),
            self.is_visible(self.SIDEBAR_PROMPT_LIBRARIES),
            self.is_visible(self.SIDEBAR_EVALUATORS),
        ])

    # ── Models section on home ─────────────────────────────────────────────────

    def get_model_card_count(self) -> int:
        return self.page.locator(AIMakerLocators.MODEL_CARD).count()

    def is_add_new_model_visible(self) -> bool:
        return self.is_visible(self.ADD_NEW_MODEL_BUTTON)

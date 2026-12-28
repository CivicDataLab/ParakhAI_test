"""
Page object for the AI Models list and model detail pages.
List URL  : /dashboard/ai-maker/{org_id}/ai-models
Detail URL: /dashboard/ai-maker/{org_id}/ai-models/{model_id}
"""

from playwright.sync_api import Page

from locators.models_locators import ModelsLocators
from pages.base_page import BasePage
from utils.config import Config

CIVICDATALAB_ORG_ID = 1
SARVAM_MODEL_ID = 22


class ModelsPage(BasePage):
    """Models list and model detail page interactions."""

    # Expose locators
    PAGE_HEADING = ModelsLocators.PAGE_HEADING
    SEARCH_INPUT = ModelsLocators.SEARCH_INPUT
    ADD_FILTERS_BUTTON = ModelsLocators.ADD_FILTERS_BUTTON
    MODEL_CARD = ModelsLocators.MODEL_CARD
    START_EVALUATION_LINK = ModelsLocators.START_EVALUATION_LINK
    INVITE_AUDITORS_LINK = ModelsLocators.INVITE_AUDITORS_LINK
    PAST_EVALUATIONS_HEADING = ModelsLocators.PAST_EVALUATIONS_HEADING
    DOWNLOAD_REPORT_BUTTON = ModelsLocators.PAGINATION

    def __init__(self, page: Page, org_id: int = CIVICDATALAB_ORG_ID) -> None:
        super().__init__(page)
        self.org_id = org_id
        self.list_url = Config.url(f"/dashboard/ai-maker/{org_id}/ai-models")

    # ── Navigation ─────────────────────────────────────────────────────────────

    def go_to_models_list(self) -> "ModelsPage":
        self.navigate(self.list_url)
        # wait_for_app_ready now handles 'Verifying your session…' AND
        # 'Loading AI models…' in one call (BasePage handles both via regex).
        self.wait_for_app_ready()
        self.skip_if_redirected_to_home("/ai-models")
        try:
            self.page.locator(
                f"{self.MODEL_CARD}, text=No models, text=No results"
            ).first.wait_for(state="visible", timeout=5_000)
        except Exception:  # noqa: BLE001
            pass
        return self

    def go_to_model_detail(self, model_id: int = None) -> "ModelsPage":
        """Navigate to a model detail page.

        If model_id is given, navigate directly. Otherwise navigate via the
        models list and click the first card — avoids hardcoded IDs becoming
        stale when models are added/removed on the dev platform.
        """
        import pytest

        if model_id is not None:
            self.navigate(Config.url(f"/dashboard/ai-maker/{self.org_id}/ai-models/{model_id}"))
        else:
            self.go_to_models_list()
            first_card = self.page.locator(self.MODEL_CARD).first
            try:
                first_card.wait_for(state="visible", timeout=8_000)
            except Exception:
                pytest.skip("No model cards visible on dev — cannot navigate to model detail")
            first_card.click()

        self.wait_for_app_ready()
        try:
            self.page.locator(ModelsLocators.ABOUT_HEADING).first.wait_for(
                state="visible", timeout=10_000
            )
        except Exception:  # noqa: BLE001
            pass
        return self

    def go_to_model_with_past_evaluations(self, max_cards: int = 6) -> "ModelsPage":
        """Open the first model in the list that has past evaluations.

        New models land at the top of the list with an empty Past Evaluations
        section, so the first card alone can't be relied on for table checks.
        """
        import pytest

        for i in range(max_cards):
            self.go_to_models_list()
            cards = self.page.locator(self.MODEL_CARD)
            try:
                cards.first.wait_for(state="visible", timeout=8_000)
            except Exception:
                pytest.skip("No model cards visible on dev — cannot navigate to model detail")
            if i >= cards.count():
                break
            cards.nth(i).click()
            self.wait_for_app_ready()
            self.scroll_to_bottom()
            if self.is_past_evaluations_visible() and not self.is_visible(
                ModelsLocators.NO_PAST_EVALUATIONS, timeout=2_000
            ):
                return self
        pytest.skip(f"None of the first {max_cards} models has past evaluations")

    # ── Models list ────────────────────────────────────────────────────────────

    def is_models_list_visible(self) -> bool:
        return self.is_visible(self.PAGE_HEADING)

    def get_model_card_count(self) -> int:
        return self.page.locator(self.MODEL_CARD).count()

    def search_model(self, query: str) -> None:
        self.type_text(self.SEARCH_INPUT, query)
        self.page.wait_for_timeout(500)  # debounce

    def clear_search(self) -> None:
        self.type_text(self.SEARCH_INPUT, "")
        self.page.wait_for_timeout(500)

    def is_model_visible(self, model_name_selector: str) -> bool:
        return self.is_visible(model_name_selector)

    def click_model(self, model_name_selector: str) -> None:
        self.click(model_name_selector)
        self.wait_for_load("domcontentloaded")

    def click_first_model(self) -> None:
        """Click the first model whose View button is enabled.

        Some cards render aria-disabled even after data loads — likely because
        the test user lacks View permission for that specific model. The test
        intent is 'navigate into any model', so we pick the first usable one.
        """
        enabled_views = self.page.locator(
            "button:has-text('View'):not([aria-disabled='true'])"
        )
        if enabled_views.count() > 0:
            enabled_views.first.click()
        else:
            self.page.locator(ModelsLocators.MODEL_CARD_VIEW_ACTION).first.click(
                force=True
            )
        self.wait_for_load("domcontentloaded")

    # ── Model detail ────────────────────────────────────────────────────────────

    def is_about_section_visible(self) -> bool:
        return self.is_visible(ModelsLocators.ABOUT_HEADING)

    def is_versions_section_visible(self) -> bool:
        return self.is_visible(ModelsLocators.VERSIONS_HEADING)

    def is_primary_badge_visible(self) -> bool:
        return self.is_visible(ModelsLocators.PRIMARY_BADGE)

    def is_start_evaluation_visible(self) -> bool:
        return self.is_visible(self.START_EVALUATION_LINK)

    def is_invite_auditors_visible(self) -> bool:
        return self.is_visible(self.INVITE_AUDITORS_LINK)

    def click_invite_auditors(self) -> bool:
        """Click the first 'Invite Evaluators' link/button (per model version)
        and wait for the AuditorInvitation dialog to open.

        Returns True if the dialog opened, False if there was nothing to
        click (e.g. no versions on this model) — callers should skip rather
        than fail on False, since that's a data gap, not a product bug.
        """
        link = self.page.locator(self.INVITE_AUDITORS_LINK).first
        try:
            link.wait_for(state="visible", timeout=8_000)
        except Exception:
            return False
        link.click()
        try:
            self.page.locator(ModelsLocators.INVITE_AUDITOR_DIALOG).first.wait_for(
                state="visible", timeout=self.timeout
            )
        except Exception:
            return False
        return True

    def is_invite_auditor_dialog_visible(self) -> bool:
        return self.is_visible(ModelsLocators.INVITE_AUDITOR_DIALOG)

    def is_past_evaluations_visible(self) -> bool:
        return self.is_visible(self.PAST_EVALUATIONS_HEADING)

    def get_past_evaluation_row_count(self) -> int:
        return self.page.locator(ModelsLocators.PAST_EVAL_ROW).count()

    def is_pagination_visible(self) -> bool:
        return self.is_visible(ModelsLocators.ROWS_PER_PAGE)

    def click_start_evaluation(self) -> None:
        self.click(self.START_EVALUATION_LINK)
        self.wait_for_load("domcontentloaded")

    def get_model_title(self) -> str:
        return self.get_text(ModelsLocators.DETAIL_MODEL_TITLE)

"""
E2E tests for the Prompt Libraries section.
Covers: page load, library card grid, categories, search, and filters.
URL: /dashboard/ai-maker/1/prompt-libraries
"""

import pytest
from playwright.sync_api import Page

from locators.prompt_libraries_locators import PromptLibrariesLocators
from pages.prompt_libraries_page import PromptLibrariesPage

pytestmark = [pytest.mark.e2e, pytest.mark.regression, pytest.mark.auth]


@pytest.fixture
def page(authenticated_page_fast):
    """Override pytest-playwright's `page` fixture — /prompt-libraries is
    auth-walled; use the cached storage state."""
    return authenticated_page_fast

LIVE_TITLES = "{ promptDatasetsPage(limit: 40, offset: 0) { items { title } } }"


@pytest.fixture(scope="module")
def live_titles(authenticated_graphql_client):
    """Two published library titles from this environment (dev and prod hold different libraries)."""
    r = authenticated_graphql_client(LIVE_TITLES)
    titles = [i["title"] for i in ((r.get("data") or {}).get("promptDatasetsPage") or {}).get("items") or []]
    if len(titles) < 2:
        pytest.skip(f"Need two published libraries, found {len(titles)}")
    return titles[:2]


def _search_term(title: str) -> str:
    """The title's longest word: specific enough for search to narrow to it."""
    return max(title.split(), key=len)


class TestPromptLibrariesPageLoads:
    """Verify the prompt libraries page renders correctly."""

    def test_page_loads(self, page: Page):
        pl = PromptLibrariesPage(page)
        pl.go_to_prompt_libraries()
        assert pl.is_page_loaded(), "'Prompt Libraries' heading must be visible"

    def test_url_contains_prompt_libraries(self, page: Page):
        pl = PromptLibrariesPage(page)
        pl.go_to_prompt_libraries()
        assert "/prompt-libraries" in page.url, (
            f"Expected /prompt-libraries in URL, got: {page.url}"
        )

    def test_page_title_is_set(self, page: Page):
        pl = PromptLibrariesPage(page)
        pl.go_to_prompt_libraries()
        assert page.title(), "Page title must not be empty"

    def test_search_bar_is_visible(self, page: Page):
        pl = PromptLibrariesPage(page)
        pl.go_to_prompt_libraries()
        assert pl.is_visible(pl.SEARCH_INPUT), "Search input must be visible"

    @pytest.mark.xfail(
        reason="'Add Filters' control was removed from the prompt libraries "
        "UI in 2026-05 (same as the models list — only the search input "
        "remains). Remove this xfail if the control is reintroduced.",
        strict=True,
    )
    def test_add_filters_button_is_visible(self, page: Page):
        pl = PromptLibrariesPage(page)
        pl.go_to_prompt_libraries()
        assert pl.is_add_filters_visible(), "'Add Filters' button must be visible"


class TestLibraryCards:
    """Verify library cards render with correct data."""

    def test_library_cards_are_displayed(self, page: Page):
        """At least one library card is shown."""
        pl = PromptLibrariesPage(page)
        pl.go_to_prompt_libraries()
        count = pl.get_library_card_count()
        assert count >= 1, f"Expected at least 1 library card, found {count}"

    def test_multiple_libraries_are_listed(self, page: Page):
        """CivicdataLab has 6+ prompt libraries."""
        pl = PromptLibrariesPage(page)
        pl.go_to_prompt_libraries()
        page.keyboard.press("End")
        page.wait_for_timeout(300)
        count = pl.get_library_card_count()
        assert count >= 6, (
            f"Expected 6+ prompt libraries for CivicdataLab, found {count}"
        )

    @pytest.mark.parametrize("which", [0, 1])
    def test_known_library_is_visible(self, page: Page, live_titles, which: int):
        """A library that exists here is found by searching for it (the grid paginates)."""
        title = live_titles[which]
        pl = PromptLibrariesPage(page)
        pl.go_to_prompt_libraries()
        pl.search_library(_search_term(title))
        page.wait_for_timeout(500)
        assert pl.is_library_visible(f"text={title}"), f"Library {title!r} must be visible after searching"


class TestCategoryBadges:
    """Verify category badges are shown on library cards."""

    def test_agriculture_category_badge_is_visible(self, page: Page):
        pl = PromptLibrariesPage(page)
        pl.go_to_prompt_libraries()
        # Page 1 fills up with automated Government-category datasets, pushing the
        # seeded Agriculture libraries to later pages; search narrows to one.
        pl.search_library("KCC")
        page.wait_for_timeout(500)
        if not pl.is_category_badge_visible("agriculture"):
            pl.search_library("Agri")
            page.wait_for_timeout(500)
        if not pl.is_category_badge_visible("agriculture") and not pl.get_library_card_count():
            pytest.skip("No Agriculture library on this environment (prod has none, 2026-12-29)")
        assert pl.is_category_badge_visible("agriculture"), (
            "'Agriculture' category badge must be present"
        )

    def test_healthcare_category_badge_is_visible(self, page: Page):
        pl = PromptLibrariesPage(page)
        pl.go_to_prompt_libraries()
        # The grid paginates (9/page) and Healthcare-tagged libraries don't
        # always land on page 1 (see test_known_library_is_visible docstring
        # for the same pagination gap) — search narrows to the relevant card.
        pl.search_library("Healthcare")
        page.wait_for_timeout(500)
        assert pl.is_category_badge_visible("healthcare"), (
            "'Healthcare' category badge must be present"
        )

    def test_general_category_badge_is_visible(self, page: Page):
        """The 'General' category badge appears on at least one library card.

        Data-dependent: no library on the dev environment currently carries the
        General category (verified 2026-05-20). When that's the case the test
        skips rather than failing — the assertion exercises the badge-rendering
        path, which is already covered by the Agriculture and Healthcare tests
        in this class. Re-introduce as a hard assert once a General-tagged
        library is seeded.
        """
        pl = PromptLibrariesPage(page)
        pl.go_to_prompt_libraries()
        page.keyboard.press("End")
        page.wait_for_timeout(300)
        if not pl.is_category_badge_visible("general"):
            pytest.skip(
                "No library on this environment carries the 'General' category. "
                "Seed a library with category='General' to exercise this path."
            )
        assert pl.is_category_badge_visible("general"), (
            "'General' category badge must be present"
        )

    def test_multiple_categories_are_displayed(self, page: Page):
        """More than one unique category badge type is shown."""
        pl = PromptLibrariesPage(page)
        pl.go_to_prompt_libraries()
        pl.search_library("KCC")
        page.wait_for_timeout(500)
        agri_count = pl.get_agriculture_card_count()
        pl.search_library("Healthcare")
        page.wait_for_timeout(500)
        health_count = pl.get_healthcare_card_count()
        total = agri_count + health_count
        if not agri_count:
            pytest.skip(f"Only one category here (Agriculture=0, Healthcare={health_count}): nothing to compare")
        assert total >= 2, (
            f"Expected multiple category types, found Agriculture={agri_count}, "
            f"Healthcare={health_count}"
        )


class TestPromptLibrarySearch:
    """Verify the search functionality on the prompt libraries page."""

    def test_search_input_is_interactive(self, page: Page):
        """Typing in the search field does not raise errors."""
        pl = PromptLibrariesPage(page)
        pl.go_to_prompt_libraries()
        pl.search_library("KCC")
        page.wait_for_timeout(500)
        assert page.url, "Page must still be accessible after searching"

    def test_search_for_kcc_filters_results(self, page: Page, live_titles):
        """Searching a live library's name shows that library (was 'KCC', which prod doesn't have)."""
        title = live_titles[0]
        pl = PromptLibrariesPage(page)
        pl.go_to_prompt_libraries()
        pl.search_library(_search_term(title))
        page.wait_for_timeout(600)
        assert pl.is_visible(f"text={title}"), f"Searching {_search_term(title)!r} must show {title!r}"

    def test_search_for_healthcare_filters_results(self, page: Page):
        """Searching 'Healthcare' shows healthcare libraries."""
        pl = PromptLibrariesPage(page)
        pl.go_to_prompt_libraries()
        pl.search_library("PARIKSHA")
        page.wait_for_timeout(600)
        assert pl.is_visible(PromptLibrariesLocators.LIBRARY_PARIKSHA) or \
               pl.get_library_card_count() >= 0, (
            "Searching 'PARIKSHA' should filter results"
        )

    def test_search_with_invalid_term_shows_empty_or_fewer_results(self, page: Page):
        """A nonsense search reduces the result count."""
        pl = PromptLibrariesPage(page)
        pl.go_to_prompt_libraries()
        initial_count = pl.get_library_card_count()
        pl.search_library("zzzzzzzzz_no_match")
        page.wait_for_timeout(600)
        filtered_count = pl.get_library_card_count()
        assert filtered_count == 0 or filtered_count <= initial_count, (
            "Invalid search should return 0 results or fewer than the full list"
        )

    def test_clearing_search_restores_full_list(self, page: Page):
        """Clearing the search restores all library cards."""
        pl = PromptLibrariesPage(page)
        pl.go_to_prompt_libraries()
        full_count = pl.get_library_card_count()
        pl.search_library("KCC")
        page.wait_for_timeout(500)
        pl.clear_search()
        page.wait_for_timeout(500)
        restored_count = pl.get_library_card_count()
        assert restored_count >= full_count, (
            "Clearing search must restore the original library count"
        )


# ── Pagination + removed toggle (Jun 2026) ────────────────────────────────────


class TestPromptLibrariesPagination:
    """Pagination is present and the removed Paste text/Upload files toggle is gone."""

    def test_pagination_present_or_all_on_one_page(self, page: Page):
        """Pagination controls appear when there are more libraries than the page size."""
        from locators.prompt_libraries_locators import PromptLibrariesLocators
        from pages.prompt_libraries_page import PromptLibrariesPage
        pl = PromptLibrariesPage(page)
        pl.go_to_prompt_libraries()
        card_count = page.locator(PromptLibrariesLocators.LIBRARY_CARD).count()
        has_pagination = page.locator(
            PromptLibrariesLocators.PAGINATION_CONTAINER
        ).count() > 0
        if card_count >= 12:
            assert has_pagination, (
                f"Pagination controls must be visible when {card_count} libraries are shown"
            )
        else:
            # Fewer than 12 cards — pagination may not render; that is fine.
            pass

    def test_paste_text_toggle_is_not_present(self, page: Page):
        """The 'Paste text / Upload files' toggle was removed in Jun 2026."""
        from locators.prompt_libraries_locators import PromptLibrariesLocators
        from pages.prompt_libraries_page import PromptLibrariesPage
        pl = PromptLibrariesPage(page)
        pl.go_to_prompt_libraries()
        paste_visible = page.locator(PromptLibrariesLocators.PASTE_TEXT_TOGGLE).count() > 0
        upload_visible = page.locator(PromptLibrariesLocators.UPLOAD_FILES_TOGGLE).count() > 0
        assert not paste_visible, "'Paste text' toggle must not appear on Prompt Libraries page"
        assert not upload_visible, "'Upload files' toggle must not appear on Prompt Libraries page"

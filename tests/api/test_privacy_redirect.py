"""
`/privacy` now forwards to the CivicDataSpace privacy page.

Covers ParakhAI-frontend#493: ParakhAI signs users in with CivicDataSpace
accounts, so the privacy policy lives on DataSpace. `/privacy` was added to
`middleware.ts`'s `publicPages` list and to `app/[locale]/privacy/page.tsx`,
which calls Next's `redirect()` to the DataSpace origin. Before this PR the
route didn't exist at all and any request to it 404'd.

Next's App Router streams the shell with a 200 before the inner Server
Component resolves, so a plain GET gets HTTP 200 with the navigation
instruction embedded in the flight payload — not a raw 3xx. The embedded
digest has the shape `NEXT_REDIRECT;replace;<url>;<status>;`.
"""

import re

import pytest
import requests

from utils.config import Config

pytestmark = [pytest.mark.api]

BASE = Config.BASE_URL.rstrip("/")
CDS_URL = Config.CDS_URL.rstrip("/")

_REDIRECT_DIGEST = re.compile(r"NEXT_REDIRECT;replace;([^;\"]+);(\d+);")


class TestPrivacyRedirect:
    def test_privacy_page_redirects_to_dataspace(self, api_client: requests.Session):
        resp = api_client.get(BASE + "/privacy", allow_redirects=False, timeout=15)
        assert resp.status_code == 200, (
            f"/privacy returned {resp.status_code}, expected 200 "
            "(the page streams a 200 shell and redirects via the embedded "
            "Next.js navigation instruction, not a raw HTTP 3xx)"
        )
        match = _REDIRECT_DIGEST.search(resp.text)
        assert match, (
            "No NEXT_REDIRECT digest found in /privacy's response body — "
            "the page no longer forwards to DataSpace"
        )
        target_url, target_status = match.group(1), match.group(2)
        assert target_url.rstrip("/") == f"{CDS_URL}/privacy", (
            f"/privacy redirects to {target_url!r}, expected {CDS_URL}/privacy"
        )
        assert target_status == "307", (
            f"/privacy's redirect status is {target_status!r}, expected 307"
        )

    def test_privacy_page_does_not_require_auth(self, api_client: requests.Session):
        """`/privacy` is in `publicPages`, so it must not bounce to sign-in."""
        resp = api_client.get(BASE + "/privacy", allow_redirects=False, timeout=15)
        assert resp.status_code != 307 or "signin" not in resp.headers.get(
            "location", ""
        ), "/privacy sent an unauthenticated caller to sign-in"
        assert "signin" not in resp.text.lower().split("next_f.push")[0], (
            "/privacy's initial shell references sign-in"
        )

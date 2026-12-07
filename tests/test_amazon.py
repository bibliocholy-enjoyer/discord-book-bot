"""Checking links to Amazon stores other than amazon.com, against a stand-in for Amazon."""

import asyncio

import aiohttp
import pytest

from bookbot import amazon
from bookbot.amazon import AmazonLinks
from bookbot.links import AMAZON_STORES
from bookbot.settings import SettingsDB

UK = AMAZON_STORES["gb"]
SEARCH = UK.search_url("Piranesi Susanna Clarke")
CANDIDATES = [("local", "LOCAL"), ("usual", "USUAL")]
CAPTCHA_PAGE = b"<html>Enter the characters you see below. /errors/validateCaptcha</html>"


class Content:
    def __init__(self, body: bytes):
        self.body = body

    async def read(self, size: int) -> bytes:
        # A little at a time, as over a real connection.
        chunk, self.body = self.body[: min(size, 1000)], self.body[min(size, 1000) :]
        return chunk


class Response:
    def __init__(self, status: int, body: bytes):
        self.status, self.content, self.closed = status, Content(body), False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def close(self):
        self.closed = True


class FakeAmazon:
    """Answers each page by its ID: an HTTP status and a body, or an exception to raise."""

    def __init__(self, pages: dict[str, object]):
        self.pages, self.asked, self.headers = pages, [], []

    def get(self, url: str, headers: dict):
        amazon_id = url.rsplit("/dp/", 1)[1]
        self.asked.append(amazon_id)
        self.headers.append(headers)
        page = self.pages.get(amazon_id, 404)
        if isinstance(page, Exception):
            raise page
        if page == "slow":
            return SlowResponse()
        if page == "captcha":
            return Response(200, CAPTCHA_PAGE)
        return Response(page, b"x" * 50_000 if page == 200 else b"Page Not Found")


class SlowResponse(Response):
    def __init__(self):
        super().__init__(200, b"")

    async def __aenter__(self):
        await asyncio.sleep(60)


@pytest.fixture
def checks():
    return []


def links(pages, checks, known=None):
    async def record(store, source, result):
        checks.append((store, source, result))

    site = FakeAmazon(pages)
    return AmazonLinks(site, known or SettingsDB(None), record), site


async def test_the_local_edition_is_linked_when_its_page_is_there(checks):
    checker, site = links({"LOCAL": 200}, checks)
    assert await checker.link(UK, CANDIDATES, SEARCH) == "https://www.amazon.co.uk/dp/LOCAL"
    assert site.asked == ["LOCAL"]
    assert checks == [("gb", "local", "found")]
    # It says what it is, rather than passing for a browser.
    assert site.headers[0]["User-Agent"].startswith("BookBot/")


async def test_a_missing_page_moves_on_to_the_next_id(checks):
    checker, site = links({"LOCAL": 404, "USUAL": 200}, checks)
    assert await checker.link(UK, CANDIDATES, SEARCH) == "https://www.amazon.co.uk/dp/USUAL"
    assert checks == [("gb", "local", "missing"), ("gb", "usual", "found")]


async def test_a_search_when_no_id_has_a_page(checks):
    checker, _ = links({}, checks)
    assert await checker.link(UK, CANDIDATES, SEARCH) == SEARCH
    assert await checker.link(UK, [], SEARCH) == SEARCH
    assert checks[-1] == ("gb", "", "search")


async def test_answers_are_remembered_so_a_book_asked_for_again_needs_no_check(checks):
    known = SettingsDB(None)
    checker, site = links({"LOCAL": 404, "USUAL": 200}, checks, known)
    await checker.link(UK, CANDIDATES, SEARCH)
    again, site_again = links({}, checks, known)
    assert await again.link(UK, CANDIDATES, SEARCH) == "https://www.amazon.co.uk/dp/USUAL"
    assert site_again.asked == []


async def test_a_captcha_is_linked_anyway_and_pauses_checks_of_that_store(checks):
    checker, site = links({"LOCAL": "captcha", "USUAL": 200}, checks)
    assert await checker.link(UK, CANDIDATES, SEARCH) == "https://www.amazon.co.uk/dp/LOCAL"
    assert await checker.link(UK, [("usual", "USUAL")], SEARCH) == (
        "https://www.amazon.co.uk/dp/USUAL"
    )
    assert site.asked == ["LOCAL"]  # not asked again so soon
    assert checks == [("gb", "local", "captcha"), ("gb", "usual", "paused")]
    # Other stores are still checked.
    assert await checker.link(AMAZON_STORES["de"], [("usual", "USUAL")], SEARCH) == (
        "https://www.amazon.de/dp/USUAL"
    )
    assert site.asked == ["LOCAL", "USUAL"]


async def test_only_the_start_of_a_page_is_read():
    checker, site = links({"LOCAL": 200}, [])
    response = Response(200, b"x" * 50_000)
    site.get = lambda url, headers: response
    await checker.link(UK, CANDIDATES, SEARCH)
    assert len(response.content.body) == 50_000 - amazon.PEEK_BYTES
    assert response.closed


async def test_a_slow_check_is_given_up_on_and_its_id_linked(checks, monkeypatch):
    monkeypatch.setattr(amazon, "CHECK_WITHIN", 0.05)
    checker, _ = links({"LOCAL": "slow"}, checks)
    assert await checker.link(UK, CANDIDATES, SEARCH) == "https://www.amazon.co.uk/dp/LOCAL"
    assert checks == [("gb", "local", "timeout")]


async def test_an_error_is_linked_anyway(checks):
    checker, _ = links({"LOCAL": aiohttp.ClientConnectionError("reset"), "USUAL": 503}, checks)
    assert await checker.link(UK, CANDIDATES, SEARCH) == "https://www.amazon.co.uk/dp/LOCAL"
    assert await checker.link(UK, [("usual", "USUAL")], SEARCH) == (
        "https://www.amazon.co.uk/dp/USUAL"
    )
    assert checks == [("gb", "local", "error"), ("gb", "usual", "error")]


async def test_a_failure_to_count_a_check_doesnt_stop_the_link():
    async def record(store, source, result):
        raise RuntimeError("disk full")

    checker = AmazonLinks(FakeAmazon({"LOCAL": 200}), SettingsDB(None), record)
    assert await checker.link(UK, CANDIDATES, SEARCH) == "https://www.amazon.co.uk/dp/LOCAL"

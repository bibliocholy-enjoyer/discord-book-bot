"""Find a link to a book that works on the Amazon store a server chose.

amazon.com gets the ID the bot has always used, unchecked, as before. Any other store
gets the best of a few candidate IDs (see links.amazon_candidates) whose page is there:
each is checked by asking for the page and reading only the start of it. If none has a
page, the link is a search on that store, which never lands on Amazon's "page not found".

A check only waits so long, and Amazon sometimes answers a check with a captcha. Either
way the ID being checked is linked anyway, since the usual one works on most stores.
What each check found is kept (see settings.py), so a book asked for again soon needs no
check at all, and is counted in the usage log, so /stats can say how often checks fail.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable

import aiohttp

from .links import AmazonStore
from .settings import SettingsDB

log = logging.getLogger(__name__)

# Seconds all the checks for one link may take together, so a reply waits on Amazon for
# at most this long. A check usually takes under a second.
CHECK_WITHIN = 2.0
# A page that exists runs to over a megabyte, but whether it is a captcha shows in the
# first few kilobytes, so only those are read.
PEEK_BYTES = 16 * 1024
# After a captcha, a store isn't checked again for this many seconds: more requests would
# only get more captchas, and each would add to the wait for a reply.
CAPTCHA_PAUSE = 10 * 60
# At most this many checks at once, to keep the requests to Amazon few.
AT_ONCE = 2
# A browser's. Amazon answered a User-Agent naming the bot with a captcha about half the
# time, and one like this one with none, in a small test from a datacenter. A check is one
# request for the start of a page, to send people to Amazon, so the owner chose this.
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36"
    " (KHTML, like Gecko) Chrome/130 Safari/537.36"
)

# What a check can find, as counted in the usage log.
FOUND, MISSING, CAPTCHA, TIMEOUT, ERROR = "found", "missing", "captcha", "timeout", "error"
# Not a check: a store wasn't checked, so soon after a captcha there.
PAUSED = "paused"
# Not a check either: no candidate had a page, so the link is a search.
SEARCH = "search"

# Called for each check, or link to a search: with the store's country, where the ID came
# from ("local", "usual", or "" for a search) and what was found.
Recorder = Callable[[str, str, str], Awaitable[None]]


class AmazonLinks:
    def __init__(
        self, session: aiohttp.ClientSession, known: SettingsDB, record: Recorder | None = None
    ):
        self._session = session
        self._known = known
        self._record = record
        self._at_once = asyncio.Semaphore(AT_ONCE)
        self._paused_until: dict[str, float] = {}  # by store, in time.monotonic()

    async def link(self, store: AmazonStore, candidates: list[tuple[str, str]], search: str) -> str:
        """The first candidate whose page is on the store, or else `search`.

        `candidates` are (where the ID came from, ID), best first. A candidate that
        couldn't be checked, for lack of time or because of a captcha, is linked anyway.
        """
        deadline = time.monotonic() + CHECK_WITHIN
        for source, amazon_id in candidates:
            url = store.page_url(amazon_id)
            known = await self._known.page_found(store.country, amazon_id)
            if known is not None:
                if known:
                    return url
                continue
            if time.monotonic() < self._paused_until.get(store.country, 0):
                await self._note(store, source, PAUSED)
                return url
            result = await self._check(url, deadline)
            await self._note(store, source, result)
            if result in (FOUND, MISSING):
                await self._known.remember_page(store.country, amazon_id, result == FOUND)
            if result == CAPTCHA:
                self._paused_until[store.country] = time.monotonic() + CAPTCHA_PAUSE
            if result != MISSING:
                return url
        await self._note(store, "", SEARCH)
        return search

    async def _check(self, url: str, deadline: float) -> str:
        """Whether the page at `url` is there: FOUND, MISSING, CAPTCHA, TIMEOUT or ERROR."""
        try:
            async with asyncio.timeout(max(0.0, deadline - time.monotonic())):
                async with self._at_once:
                    return await self._fetch(url)
        except TimeoutError:
            return TIMEOUT
        except aiohttp.ClientError as error:
            log.warning("Could not check %s: %s", url, error)
            return ERROR

    async def _fetch(self, url: str) -> str:
        headers = {"User-Agent": USER_AGENT, "Accept": "text/html"}
        async with self._session.get(url, headers=headers) as response:
            if response.status == 404:
                return MISSING
            start = b""
            while len(start) < PEEK_BYTES:
                chunk = await response.content.read(PEEK_BYTES - len(start))
                if not chunk:
                    break
                start += chunk
            # Hang up rather than download the rest of the page.
            response.close()
        if b"captcha" in start.lower():
            return CAPTCHA
        if response.status == 200:
            return FOUND
        log.warning("Checking %s got HTTP %s", url, response.status)
        return ERROR

    async def _note(self, store: AmazonStore, source: str, result: str) -> None:
        log.info("Amazon %s, %s ID: %s", store.host, source or "no", result)
        if self._record is None:
            return
        try:
            await self._record(store.country, source, result)
        except Exception:
            log.exception("Could not count an Amazon link check")

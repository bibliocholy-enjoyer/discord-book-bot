"""Each server's settings, and what the bot has learned about Amazon's pages, in SQLite.

Settings are chosen with /settings by people who can manage the server. Nothing about
who chose them is kept: only the server's ID, each setting and when it was last changed.

The file is SETTINGS_DB. Without it, settings are kept in memory and forgotten when the
bot restarts, which is fine for trying the bot out but not for running it.
"""

import asyncio
import sqlite3
import threading
from dataclasses import dataclass, fields, replace
from datetime import UTC, datetime, timedelta

from .links import AMAZON_STORES, TITLE_SITES, US_STORE, AmazonStore

_SCHEMA = """
CREATE TABLE IF NOT EXISTS server_settings (
    guild_id INTEGER NOT NULL,
    name TEXT NOT NULL,                  -- a field of ServerSettings
    value TEXT NOT NULL,
    changed_at TEXT NOT NULL,            -- UTC, ISO 8601
    PRIMARY KEY (guild_id, name)
);

-- Whether a book's page exists on one of Amazon's stores, as last checked (see amazon.py).
CREATE TABLE IF NOT EXISTS amazon_pages (
    store TEXT NOT NULL,                 -- the store's country, as in links.AMAZON_STORES
    amazon_id TEXT NOT NULL,             -- an ASIN or ISBN-10
    found INTEGER NOT NULL,              -- 1 if the page was there, 0 if Amazon said 404
    checked_at TEXT NOT NULL,
    PRIMARY KEY (store, amazon_id)
);
"""

# How long a check's answer is trusted. A missing page is checked again sooner, since
# books are often listed on a store some time after they come out.
FOUND_FOR = timedelta(days=30)
MISSING_FOR = timedelta(days=7)


@dataclass(frozen=True)
class ServerSettings:
    title_link: str = "hardcover"  # one of links.TITLE_SITES
    amazon_store: str = "us"  # a key of links.AMAZON_STORES

    @property
    def store(self) -> AmazonStore:
        return AMAZON_STORES.get(self.amazon_store, US_STORE)


DEFAULTS = ServerSettings()
# What each setting may be set to.
CHOICES = {"title_link": TITLE_SITES, "amazon_store": tuple(AMAZON_STORES)}


def _now() -> datetime:
    return datetime.now(UTC)


class SettingsDB:
    def __init__(self, path: str | None):
        self.persistent = bool(path)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path or ":memory:", check_same_thread=False, timeout=10)
        with self._lock, self._db:
            self._db.executescript(_SCHEMA)
        # Every message the bot answers needs its server's settings, so they are read once.
        self._servers: dict[int, ServerSettings] = {}

    def close(self) -> None:
        self._db.close()

    async def for_server(self, guild_id: int | None) -> ServerSettings:
        """A server's settings; the defaults for a DM, or a server that never chose any."""
        if guild_id is None:
            return DEFAULTS
        settings = self._servers.get(guild_id)
        if settings is None:
            settings = self._servers[guild_id] = await asyncio.to_thread(self._load, guild_id)
        return settings

    async def change(self, guild_id: int, name: str, value: str) -> ServerSettings:
        """Set one of a server's settings; returns them all as they are now."""
        if value not in CHOICES.get(name, ()):
            raise ValueError(f"{name} can't be {value!r}")
        await asyncio.to_thread(self._save, guild_id, name, value)
        settings = replace(await self.for_server(guild_id), **{name: value})
        self._servers[guild_id] = settings
        return settings

    async def page_found(self, store: str, amazon_id: str) -> bool | None:
        """Whether this ID has a page on the store, if a recent enough check said."""
        return await asyncio.to_thread(self._page_found, store, amazon_id)

    async def remember_page(self, store: str, amazon_id: str, found: bool) -> None:
        await asyncio.to_thread(self._remember_page, store, amazon_id, found)

    def _load(self, guild_id: int) -> ServerSettings:
        with self._lock:
            rows = self._db.execute(
                "SELECT name, value FROM server_settings WHERE guild_id = ?", (guild_id,)
            ).fetchall()
        # A setting that has since been removed, or a value no longer offered, is ignored.
        known = {field.name for field in fields(ServerSettings)}
        chosen = {name: value for name, value in rows if name in known and value in CHOICES[name]}
        return replace(DEFAULTS, **chosen)

    def _save(self, guild_id: int, name: str, value: str) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO server_settings (guild_id, name, value, changed_at)"
                " VALUES (?, ?, ?, ?) ON CONFLICT (guild_id, name)"
                " DO UPDATE SET value = excluded.value, changed_at = excluded.changed_at",
                (guild_id, name, value, _now().isoformat(timespec="seconds")),
            )

    def _page_found(self, store: str, amazon_id: str) -> bool | None:
        with self._lock:
            row = self._db.execute(
                "SELECT found, checked_at FROM amazon_pages WHERE store = ? AND amazon_id = ?",
                (store, amazon_id),
            ).fetchone()
        if row is None:
            return None
        found, checked_at = bool(row[0]), datetime.fromisoformat(row[1])
        if _now() - checked_at > (FOUND_FOR if found else MISSING_FOR):
            return None
        return found

    def _remember_page(self, store: str, amazon_id: str, found: bool) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO amazon_pages (store, amazon_id, found, checked_at)"
                " VALUES (?, ?, ?, ?)",
                (store, amazon_id, int(found), _now().isoformat(timespec="seconds")),
            )

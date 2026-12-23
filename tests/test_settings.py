"""Server settings: where they are kept, the /settings panel, and replies following them."""

from datetime import timedelta
from types import SimpleNamespace

import discord
import pytest

from bookbot import settings as settingsmod
from bookbot.bot import WELCOME, BookBot, SettingsButton, SettingSelect
from bookbot.formatting import book_embed, fill_in_card
from bookbot.hardcover import Book, Edition
from bookbot.links import AMAZON_STORES, Links
from bookbot.settings import DEFAULTS, ServerSettings, SettingsDB
from tests import test_edits
from tests.test_bot import Recorder
from tests.test_edits import FakeMessage, command, server_command

bot = test_edits.bot
GUILD = 10  # FakeMessage's server


# --- Keeping them -------------------------------------------------------------------------


async def test_a_server_has_the_defaults_until_it_chooses(tmp_path):
    db = SettingsDB(str(tmp_path / "settings.db"))
    assert await db.for_server(GUILD) == DEFAULTS
    assert await db.for_server(None) == DEFAULTS
    assert DEFAULTS.store is AMAZON_STORES["us"]


async def test_choices_are_saved_and_survive_a_restart(tmp_path):
    path = str(tmp_path / "settings.db")
    db = SettingsDB(path)
    await db.change(GUILD, "amazon_store", "gb")
    changed = await db.change(GUILD, "title_link", "amazon")
    assert changed == ServerSettings(title_link="amazon", amazon_store="gb")
    db.close()
    again = SettingsDB(path)
    assert await again.for_server(GUILD) == changed
    assert await again.for_server(GUILD + 1) == DEFAULTS
    assert again.persistent and not SettingsDB(None).persistent


async def test_only_offered_choices_are_taken(tmp_path):
    db = SettingsDB(str(tmp_path / "settings.db"))
    with pytest.raises(ValueError):
        await db.change(GUILD, "amazon_store", "atlantis")
    with pytest.raises(ValueError):
        await db.change(GUILD, "colour", "blue")
    # One saved before a store was taken off the list is ignored.
    db._db.execute("INSERT INTO server_settings VALUES (?, 'amazon_store', 'zz', '')", (GUILD,))
    db._db.execute("INSERT INTO server_settings VALUES (?, 'retired', 'x', '')", (GUILD,))
    assert await db.for_server(GUILD) == DEFAULTS


async def test_amazon_pages_are_remembered_for_a_while(monkeypatch):
    db = SettingsDB(None)
    await db.remember_page("gb", "FOUND", True)
    await db.remember_page("gb", "GONE", False)
    assert await db.page_found("gb", "FOUND") is True
    assert await db.page_found("gb", "GONE") is False
    assert await db.page_found("de", "FOUND") is None
    now = settingsmod._now()
    monkeypatch.setattr(settingsmod, "_now", lambda: now + timedelta(days=8))
    assert await db.page_found("gb", "FOUND") is True
    assert await db.page_found("gb", "GONE") is None  # missing pages are checked sooner
    monkeypatch.setattr(settingsmod, "_now", lambda: now + timedelta(days=31))
    assert await db.page_found("gb", "FOUND") is None


# --- The /settings panel -------------------------------------------------------------------


def settings_interaction(bot, calls, guild=GUILD, integration=True):
    return SimpleNamespace(
        client=bot,
        guild=SimpleNamespace(id=guild, name="RfM") if guild else None,
        is_guild_integration=lambda: integration,
        response=Recorder(calls),
    )


def menus(view):
    """Each menu of the panel, by setting, with the option it shows as chosen."""
    return {
        item.name: next(option.value for option in item.item.options if option.default)
        for item in view.children
    }


async def test_settings_shows_the_servers_choices_privately(bot):
    await bot.settings.change(GUILD, "amazon_store", "ca")
    calls = []
    await bot.handle_settings(settings_interaction(bot, calls))
    [(name, kwargs)] = calls
    assert name == "send_message" and kwargs["ephemeral"] is True
    assert kwargs["args"][0].startswith("**BookBot settings for RfM**")
    assert menus(kwargs["view"]) == {"title_link": "hardcover", "amazon_store": "ca"}
    store_menu = kwargs["view"].children[1].item
    assert len(store_menu.options) == len(AMAZON_STORES) <= 25
    assert store_menu.options[0].label == "Amazon store: amazon.com"


async def test_settings_are_only_for_servers_that_added_the_bot(bot):
    for interaction in (
        settings_interaction(bot, calls := [], guild=None),
        settings_interaction(bot, calls, integration=False),
    ):
        await bot.handle_settings(interaction)
    assert [kwargs["ephemeral"] for _, kwargs in calls] == [True, True]
    assert all("added BookBot" in kwargs["args"][0] for _, kwargs in calls)


# --- The welcome message -------------------------------------------------------------------


@pytest.fixture
def joined(bot, monkeypatch):
    """Add the bot to a server with this system channel; returns what the owner was told."""

    async def join(channel):
        told = []

        async def tell_owner(text):
            told.append(text)

        monkeypatch.setattr(bot, "tell_owner", tell_owner)
        guild = SimpleNamespace(id=GUILD, name="RfM", member_count=5, system_channel=channel)
        await bot.on_guild_join(guild)
        return told

    return join


async def test_a_new_server_is_welcomed_with_a_settings_button(joined):
    sent = []

    async def send(text, view):
        sent.append((text, view))

    assert len(await joined(SimpleNamespace(send=send))) == 1
    [(text, view)] = sent
    assert text == WELCOME and len(text) <= 2000
    [button] = view.children
    assert isinstance(button, SettingsButton)
    assert view.is_persistent()


async def test_no_welcome_where_the_bot_cannot_post_one(joined):
    async def send(text, view):
        raise discord.Forbidden(SimpleNamespace(status=403, reason="Forbidden"), "no")

    # Either way the owner still hears about the new server.
    assert len(await joined(None)) == 1
    assert len(await joined(SimpleNamespace(send=send))) == 1


@pytest.mark.parametrize("manager", [True, False])
async def test_the_settings_button_is_only_for_people_who_manage_the_server(bot, manager):
    calls = []
    interaction = settings_interaction(bot, calls)
    interaction.permissions = discord.Permissions(manage_guild=manager)
    await SettingsButton().callback(interaction)
    [(name, kwargs)] = calls
    assert name == "send_message" and kwargs["ephemeral"] is True
    if manager:
        assert menus(kwargs["view"]) == {"title_link": "hardcover", "amazon_store": "us"}
    else:
        assert "Only people who can manage" in kwargs["args"][0]
        assert "view" not in kwargs


# --- Choosing in the panel -----------------------------------------------------------------


async def choose(bot, name, value):
    """Pick an option in the /settings panel; returns what the panel was changed to."""
    select = discord.ui.Select()
    select._values = [value]
    calls = []
    await SettingSelect(name, select).callback(settings_interaction(bot, calls))
    return calls


async def test_a_choice_is_saved_at_once_and_shown(bot):
    [(name, kwargs)] = await choose(bot, "amazon_store", "gb")
    assert name == "edit_message"
    assert menus(kwargs["view"]) == {"title_link": "hardcover", "amazon_store": "gb"}
    assert (await bot.settings.for_server(GUILD)).amazon_store == "gb"
    # The menus keep working after a restart, by their custom_id.
    assert [item.item.custom_id for item in kwargs["view"].children] == [
        "bookbot:setting:title_link",
        "bookbot:setting:amazon_store",
    ]


async def test_a_choice_no_longer_offered_asks_again(bot):
    [(name, kwargs)] = await choose(bot, "amazon_store", "atlantis")
    assert kwargs["content"].startswith("That choice isn't available")
    assert await bot.settings.for_server(GUILD) == DEFAULTS


# --- Replies following them ------------------------------------------------------------------

PIRANESI = test_edits.PIRANESI  # has a cover and blurb, so Hardcover would be the title
EDITIONS = [
    Edition(id=1, asin="B0US", isbn_10=None, is_audio=False, country="us", language="en"),
    Edition(id=2, asin=None, isbn_10="1526622424", is_audio=False, country="gb", language="en"),
]


@pytest.fixture
def real_links(bot):
    """The bot's own links_for, with Hardcover and Amazon stood in for."""
    linked = []

    async def external_ids(book_id):
        return EDITIONS, {1: "50202953"}

    async def link(store, candidates, search):
        linked.append((store.country, candidates))
        return store.page_url(candidates[0][1])

    bot.hardcover = SimpleNamespace(external_ids=external_ids)
    bot.amazon = SimpleNamespace(link=link)
    bot.links_for = BookBot.links_for.__get__(bot)
    return linked


def amazon_link(embed):
    return embed.description.split(" · ")[-1]


async def test_amazon_com_is_linked_unchecked_by_default(bot, real_links):
    message = FakeMessage("{piranesi}")
    await bot.on_message(message)
    [card] = message.replies[0].embeds
    assert amazon_link(card) == "[Amazon](https://www.amazon.com/dp/B0US)"
    assert card.url == "https://hardcover.app/id/book/4"
    assert real_links == []


async def test_a_server_gets_its_chosen_store_and_title_link(bot, real_links):
    await bot.settings.change(GUILD, "amazon_store", "gb")
    await bot.settings.change(GUILD, "title_link", "amazon")
    message = FakeMessage("{piranesi} {nothing}")
    await bot.on_message(message)
    [card] = message.replies[0].embeds
    assert amazon_link(card) == "[Amazon UK](https://www.amazon.co.uk/dp/1526622424)"
    assert card.url == "https://www.amazon.co.uk/dp/1526622424"
    assert real_links == [("gb", [("local", "1526622424"), ("usual", "B0US")])]
    # The search for a book that wasn't found is on that store too.
    assert (
        "or [Amazon UK](<https://www.amazon.co.uk/s?k=nothing&i=stripbooks>)"
        in (message.replies[0].shown["content"])
    )


async def test_goodreads_titles(bot, real_links):
    await bot.settings.change(GUILD, "title_link", "goodreads")
    message = FakeMessage("{piranesi}")
    await bot.on_message(message)
    assert message.replies[0].embeds[0].url == "https://www.goodreads.com/book/show/50202953"


async def test_book_follows_the_servers_settings_only_where_the_server_added_the_bot(
    bot, real_links
):
    await bot.settings.change(GUILD, "amazon_store", "gb")
    place = FakeMessage("")
    await bot.handle_command(server_command(place), "piranesi")
    assert "Amazon UK" in place.replies[-1].embeds[0].description
    # Someone using the bot from their own account, in a server without it.
    used_from_account = server_command(place)
    used_from_account.is_guild_integration = lambda: False
    await bot.handle_command(used_from_account, "piranesi")
    assert "[Amazon](https://www.amazon.com/" in place.replies[-1].embeds[0].description
    # And in a DM.
    calls = []
    await bot.handle_command(command(calls), "piranesi")
    assert "[Amazon](https://www.amazon.com/" in calls[0][1]["embeds"][0].description


async def test_a_book_switched_with_wrong_book_follows_the_settings_too(bot, real_links):
    await bot.settings.change(GUILD, "amazon_store", "gb")
    message = FakeMessage("{dune}")
    await bot.on_message(message)
    reply = message.replies[0]
    await test_edits.pick(bot, reply, test_edits.DUNE_MESSIAH)
    assert "Amazon UK" in reply.embeds[0].description


def test_filling_in_a_card_leaves_a_chosen_title_link_alone():
    book = Book(id=4, title="Piranesi", description="Halls.", cover_url="https://c")
    links = Links("https://hardcover.app/id/book/4", "https://g", "https://a", "Amazon", "amazon")
    embed = book_embed(Book(id=4, title="Piranesi"), links)
    assert embed.url == "https://a"
    fill_in_card(embed, book, "amazon")
    assert embed.url == "https://a" and embed.thumbnail.url == "https://c"
    fill_in_card(embed, book)
    assert embed.url == "https://hardcover.app/id/book/4"

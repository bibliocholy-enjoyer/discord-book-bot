import discord
import pytest

from bookbot.formatting import (
    CARD_COLORS,
    alternative_label,
    book_embed,
    fill_in_card,
    format_position,
    not_found_line,
    truncate,
)
from bookbot.hardcover import Author, Book
from bookbot.links import Links

LINKS = Links(
    hardcover="https://hardcover.app/id/book/7",
    goodreads="https://www.goodreads.com/book/show/1",
    amazon="https://www.amazon.com/dp/B000",
)


def test_truncate():
    assert truncate("short", 10) == "short"
    assert truncate("one two three four", 12) == "one two…"
    assert truncate("spread\n\nover   lines", 50) == "spread over lines"


def test_format_position():
    assert format_position(1.0) == "1"
    assert format_position(2.5) == "2.5"


def test_full_embed():
    book = Book(
        id=7,
        title="Iron Flame",
        authors=[Author(id=9, name="Rebecca Yarros")],
        series_name="The Empyrean",
        series_position=2.0,
        series_length=5,
        description="word " * 200,
        rating=4.3414,
        ratings_count=1227,
        release_year=2023,
        pages=640,
        genres=["Fantasy", "Romance", "Dragons", "New Adult"],
        cover_url="https://example.com/cover.jpg",
    )
    embed = book_embed(book, LINKS)
    assert embed.title == "**Iron Flame** by Rebecca Yarros"
    assert embed.url == LINKS.hardcover
    assert embed.description.split("\n") == [
        "*The Empyrean #2 of 5*",
        "2023 · 640 pages · Fantasy, Romance",
        f"[Hardcover]({LINKS.hardcover}) · [Goodreads]({LINKS.goodreads})"
        f" · [Amazon]({LINKS.amazon})",
    ]
    assert embed.thumbnail.url == "https://example.com/cover.jpg"
    assert embed.color.value == 0xE5484D
    # Kept compact for phones: everything is in the title and the three lines above.
    assert embed.fields == []
    assert embed.footer.text is None


def test_many_authors_are_summarized():
    authors = [Author(id=i, name=f"Author {i}") for i in range(5)]
    embed = book_embed(Book(id=7, title="Anthology", authors=authors), LINKS)
    assert embed.title == "**Anthology** by Author 0, Author 1 and others"


def test_sparse_embed_has_title_and_links():
    embed = book_embed(Book(id=7, title="Mystery [Draft] *2*"), LINKS)
    assert embed.title == "**Mystery [Draft] \\*2\\***"
    # Hardcover has no cover or blurb for it, so the title goes where they can be found.
    assert embed.url == LINKS.goodreads
    assert embed.description.split("\n") == [
        f"[Hardcover]({LINKS.hardcover}) · [Goodreads]({LINKS.goodreads})"
        f" · [Amazon]({LINKS.amazon})",
    ]
    assert embed.thumbnail.url is None


@pytest.mark.parametrize(
    ("facts", "expected"),
    [
        ({"release_year": 2024, "pages": 312}, "2024 · 312 pages · Fantasy"),
        ({"release_year": 2024}, "2024 · Fantasy"),
        ({"pages": 312}, "312 pages · Fantasy"),
    ],
)
def test_genres_share_the_line_under_the_title(facts, expected):
    embed = book_embed(Book(id=7, title="Solo", genres=["Fantasy"], **facts), LINKS)
    assert embed.description.split("\n") == [
        expected,
        f"[Hardcover]({LINKS.hardcover}) · [Goodreads]({LINKS.goodreads})"
        f" · [Amazon]({LINKS.amazon})",
    ]


def test_a_very_long_title_fits_the_title_field():
    authors = [Author(id=1, name="_" * 60)]
    embed = book_embed(Book(id=7, title="*" * 300, authors=authors), LINKS)
    assert len(embed.title) <= 256


def test_stripe_colors_go_in_order_and_start_over():
    book = Book(id=7, title="Solo")
    colors = [str(book_embed(book, LINKS, position).color) for position in range(6)]
    assert colors == [*CARD_COLORS, CARD_COLORS[0]]


def test_genres_follow_the_title_when_year_and_pages_are_unknown():
    embed = book_embed(Book(id=7, title="Solo", genres=["Fantasy", "Romance"]), LINKS)
    assert embed.description.split("\n")[0] == "Fantasy, Romance"


def test_genres_in_other_languages_give_way_to_english_ones():
    genres = ["Paranormal", "ロマンチックコメディ", "Commedia romantica", "Romantic Comedy"]
    embed = book_embed(Book(id=7, title="Solo", genres=genres), LINKS)
    assert embed.description.split("\n")[0] == "Paranormal, Romantic Comedy"


def test_genres_in_other_languages_are_shown_when_there_are_no_english_ones():
    embed = book_embed(Book(id=7, title="Solo", genres=["Powieść", "Narrativa"]), LINKS)
    assert embed.description.split("\n")[0] == "Powieść, Narrativa"


def test_not_found_line_escapes_markdown_and_links_searches():
    line = not_found_line("**Bold** & Brash")
    assert r"\*\*Bold\*\*" in line
    assert "https://www.goodreads.com/search?q=%2A%2ABold%2A%2A+%26+Brash" in line
    assert "https://www.amazon.com/s?k=%2A%2ABold%2A%2A+%26+Brash" in line
    assert "[Search for it on Goodreads](" in line and "or [Amazon](" in line


@pytest.mark.parametrize(
    ("position", "length", "expected"),
    [
        (1.0, 3, "*The Kiss Quotient #1 of 3*"),
        (1.5, 3, "*The Kiss Quotient #1.5 of 3*"),
        (1.0, None, "*The Kiss Quotient #1*"),
        (4.0, 3, "*The Kiss Quotient #4*"),
        (None, 3, "*The Kiss Quotient*"),
    ],
)
def test_series_line_shows_the_series_length(position, length, expected):
    book = Book(
        id=7,
        title="The Kiss Quotient",
        series_name="The Kiss Quotient",
        series_position=position,
        series_length=length,
    )
    assert book_embed(book, LINKS).description.split("\n")[0] == expected


def test_alternative_label():
    book = Book(id=1, title="Dune", authors=[Author(id=1, name="Frank Herbert")], release_year=1965)
    assert alternative_label(book) == "Dune — Frank Herbert (1965)"
    assert len(alternative_label(Book(id=1, title="x" * 300))) <= 100


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("[Hardcover](h)", "1965 · 412 pages\n[Hardcover](h)"),
        ("Published 2020\n[Hardcover](h)", "1965 · 412 pages\n[Hardcover](h)"),
        ("2020 · 300 pages\n[Hardcover](h)", "1965 · 412 pages\n[Hardcover](h)"),
        ("2020\n[Hardcover](h)", "1965 · 412 pages\n[Hardcover](h)"),
        ("412 pages\n*Dune #1*", "1965 · 412 pages\n*Dune #1*"),
        ("", "1965 · 412 pages"),
        (
            "2020 · 300 pages · Fantasy\n[Hardcover](h)",
            "1965 · 412 pages · Fantasy\n[Hardcover](h)",
        ),
        ("2020 · Fantasy, Romance", "1965 · 412 pages · Fantasy, Romance"),
        ("Fantasy\n[Hardcover](h)", "1965 · 412 pages · Fantasy\n[Hardcover](h)"),
        ("2020 · 300 pages\nFantasy\n[Hardcover](h)", "1965 · 412 pages\nFantasy\n[Hardcover](h)"),
        ("*Dune #1* · Fantasy", "*Dune #1* · Fantasy\n1965 · 412 pages"),
        ("*Dune #1 of 6*\n[Hardcover](h)", "*Dune #1 of 6*\n1965 · 412 pages\n[Hardcover](h)"),
        ("*Dune #1 of 6*\n2020 · Fantasy", "*Dune #1 of 6*\n1965 · 412 pages · Fantasy"),
        (
            "*Dune #1 of 6*\nFantasy\n[Hardcover](h)",
            "*Dune #1 of 6*\n1965 · 412 pages · Fantasy\n[Hardcover](h)",
        ),
    ],
)
def test_filling_in_a_card_puts_in_or_replaces_the_year_and_pages(before, after):
    embed = discord.Embed(title="Dune", description=before)
    book = Book(id=1, title="Dune", cover_url="https://c", release_year=1965, pages=412)
    fill_in_card(embed, book)
    assert embed.description == after

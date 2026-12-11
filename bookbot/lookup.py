"""Turn a free-text query into the best matching Hardcover book."""

import asyncio
import difflib
import re
import unicodedata
from dataclasses import dataclass, field

from .hardcover import Book, HardcoverClient, SearchHit
from .parsing import split_title_author

MAX_ALTERNATIVES = 5
TITLE_SIMILARITY = 0.8


@dataclass(frozen=True)
class LookupResult:
    book: Book | None
    # The chosen book first, then other plausible matches, for the "Not it?" menu.
    alternatives: list[Book] = field(default_factory=list)


def _normalize(text: str) -> str:
    """Lowercase, strip accents, and turn punctuation (including hyphens) into spaces."""
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def _without_article(normalized: str) -> str:
    return re.sub(r"^(the|a|an) (?=\S)", "", normalized)


def title_key(title: str) -> str:
    """A title reduced for spotting duplicates: no case, accents, punctuation or article."""
    return _without_article(_normalize(title))


def is_same_title(query: str, title: str) -> bool:
    """Whether a query is a book's title, give or take a leading article or a subtitle.

    "everlasting" is "The Everlasting"; "mistborn" is "Mistborn: The Final Empire".
    """
    wanted = _without_article(_normalize(query))
    candidates = {title, title.split(":")[0]}
    return bool(wanted) and wanted in {_without_article(_normalize(c)) for c in candidates}


def title_similarity(query: str, title: str) -> float:
    return difflib.SequenceMatcher(None, _normalize(query), _normalize(title)).ratio()


def author_match(wanted: str, author_names: list[str]) -> int:
    """2 if `wanted` is (nearly) one of the names, 1 if only the surname fits, else 0.

    Tolerates misspellings and missing initials: "Alix Harrow" ~ "Alix E. Harrow".
    """
    wanted = _normalize(wanted)
    if not wanted:
        return 0
    best = 0
    for name in author_names:
        name = _normalize(name)
        if not name:
            continue
        if difflib.SequenceMatcher(None, wanted, name).ratio() >= 0.8:
            return 2
        wanted_surname, surname = wanted.split()[-1], name.split()[-1]
        if difflib.SequenceMatcher(None, wanted_surname, surname).ratio() > 0.8:
            best = 1
    return best


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+", _normalize(text)))


def _has_query_numbers(query: str, book: Book) -> bool:
    """Whether every number in the query is in the book's title or is its series position.

    "conduit 3" reads almost exactly like "Conduit 2", but it asks for a different book.
    """
    have = _numbers(book.title)
    if book.series_position is not None:
        have |= _numbers(f"{book.series_position:g}")
    return _numbers(query) <= have


def _is_series_entry(query: str, book: Book) -> bool:
    """Whether the query names the book's series and its place in it.

    "the academy's conduit 1" is "The Academy's Conduit: An Isekai Adventure", number 1
    in "The Academy's Conduit", though its title has no 1 in it. "book 1", "vol. 1" and
    "#1" work too.
    """
    numbers = re.findall(r"\d+(?:\.\d+)?", query)
    if len(numbers) != 1 or book.series_position is None or not book.series_name:
        return False
    if float(numbers[0]) != book.series_position:
        return False
    rest = re.sub(r"\b(book|vol|volume)\b", " ", _normalize(query.replace(numbers[0], " ")))
    wanted, series = _without_article(" ".join(rest.split())), title_key(book.series_name)
    return bool(wanted) and difflib.SequenceMatcher(None, wanted, series).ratio() >= 0.8


def _plausible(hits: list[SearchHit], query: str) -> list[SearchHit]:
    """Drop hits the search engine only reached by ignoring words of the query.

    Those are usually unrelated books, unless the title still reads like the query: the
    engine treats "Forget-Me-Not" as one word, so "forget me not" matches none of it. A
    title that differs only in a number is not close, though: it is another book in the
    series, which is what the engine finds when it drops the number from the query. When
    the query is a series and a number, the book at that place in the series is kept,
    whatever its title.
    """
    return [
        hit
        for hit in hits
        if hit.tokens_dropped == 0
        or (
            title_similarity(query, hit.book.title) >= TITLE_SIMILARITY
            and _has_query_numbers(query, hit.book)
        )
        or _is_series_entry(query, hit.book)
    ]


def _result(pick: SearchHit, others: list[SearchHit]) -> LookupResult:
    books = [pick.book]
    for hit in others:
        if all(hit.book.id != book.id for book in books):
            books.append(hit.book)
    return LookupResult(book=books[0], alternatives=books[:MAX_ALTERNATIVES])


async def _find_by_title_and_author(
    client: HardcoverClient, title: str, author: str
) -> LookupResult | None:
    hits = _plausible(await client.search(title, titles_only=True, per_page=15), title)
    scored = [(author_match(author, hit.book.author_names), hit) for hit in hits]
    for wanted_score in (2, 1):
        by_author = [hit for score, hit in scored if score >= wanted_score]
        if by_author:
            return _result(by_author[0], by_author + hits)
    return None


def _is_title_of(title: str, book: Book) -> bool:
    """Whether `title` is the book's title, or the start of it, or close to it.

    "Princess of the Void" is "Princess of the Void - Volume 1: Maekyon".
    """
    if is_same_title(title, book.title) or _is_series_entry(title, book):
        return True
    if not _has_query_numbers(title, book):
        return False
    wanted, have = title_key(title), title_key(book.title)
    return bool(wanted) and (
        have.startswith(wanted + " ") or title_similarity(title, book.title) >= TITLE_SIMILARITY
    )


async def _find_among_authors_books(
    client: HardcoverClient, title: str, author: str
) -> LookupResult | None:
    """Look through the author's books for the title.

    Hardcover's search index sometimes lacks a book that its database has, while the
    author is still indexed. Costs two requests, so it is the last resort.
    """
    authors = [a for a in await client.search_authors(author) if author_match(author, [a.name])]
    if not authors:
        return None
    best = max(author_match(author, [a.name]) for a in authors)
    ids = [a.id for a in authors if author_match(author, [a.name]) == best][:3]
    books = [b for b in await client.books_by_authors(ids) if _is_title_of(title, b)]
    if not books:
        return None
    # Already most popular first; a book whose title *is* the query goes ahead of those
    # whose title only starts with it.
    books.sort(key=lambda b: not is_same_title(title, b.title))
    return LookupResult(book=books[0], alternatives=books[:MAX_ALTERNATIVES])


async def _find_by_whole_query(client: HardcoverClient, query: str) -> LookupResult:
    # The default search ranks by text match, which buries a popular "The Everlasting"
    # under every obscure book titled exactly "Everlasting". The titles-only search ranks
    # by popularity, which surfaces it. Use both and choose between them here.
    by_match, by_popularity = await asyncio.gather(
        client.search(query, per_page=MAX_ALTERNATIVES),
        client.search(query, titles_only=True, per_page=10),
    )
    by_match, by_popularity = _plausible(by_match, query), _plausible(by_popularity, query)
    candidates = by_match + by_popularity
    if not candidates:
        return LookupResult(book=None)

    # Start from the best text match, and prefer a book whose title *is* the query only
    # if it is more popular: {hobbit} should stay "The Hobbit, or There and Back Again"
    # rather than become "The Hobbit: An Unexpected Journey - Visual Companion".
    same_title = [hit for hit in candidates if is_same_title(query, hit.book.title)]
    pick = max([candidates[0], *same_title], key=lambda hit: hit.book.users_count)
    return _result(pick, candidates)


async def find_book(client: HardcoverClient, query: str) -> LookupResult:
    """Find the book a query refers to.

    Searching "Title by Author" verbatim tends to surface study guides and box sets, so
    when the query looks like it names an author we search the title alone and pick the
    result by that author. If that finds nothing we search the whole query as written,
    and if that finds nothing either, we look through the author's books.
    """
    split = split_title_author(query)
    if split:
        result = await _find_by_title_and_author(client, *split)
        if result:
            return result
    result = await _find_by_whole_query(client, query)
    if result.book is None and split:
        return await _find_among_authors_books(client, *split) or result
    return result

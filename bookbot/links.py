"""Build links to a book on Hardcover, Goodreads and Amazon."""

import re
from dataclasses import dataclass
from urllib.parse import quote_plus

from .hardcover import Book, Edition

# Where a card's title can link, as a server's settings name them (see settings.py).
TITLE_SITES = ("hardcover", "goodreads", "amazon")


@dataclass(frozen=True)
class AmazonStore:
    """One of Amazon's country stores that sells books."""

    country: str  # lowercase two-letter code, as Hardcover gives an edition's country
    host: str  # "www.amazon.co.uk"
    name: str  # the country, for the settings menu
    flag: str
    # How the card's link reads: "Amazon UK". The US store's is plain "Amazon", as before
    # there was a choice.
    label: str

    def page_url(self, amazon_id: str) -> str:
        return f"https://{self.host}/dp/{amazon_id}"

    def search_url(self, query: str) -> str:
        # i=stripbooks keeps the search to books.
        return f"https://{self.host}/s?k={quote_plus(query[:150])}&i=stripbooks"


def _store(country: str, domain: str, name: str, flag: str, label: str = "") -> AmazonStore:
    short = "UK" if country == "gb" else country.upper()
    return AmazonStore(country, f"www.amazon.{domain}", name, flag, label or f"Amazon {short}")


US_STORE = _store("us", "com", "United States", "🇺🇸", label="Amazon")
# The settings menu lists them in this order: the default first, then by country.
AMAZON_STORES = {
    store.country: store
    for store in [
        US_STORE,
        _store("au", "com.au", "Australia", "🇦🇺"),
        _store("be", "com.be", "Belgium", "🇧🇪"),
        _store("br", "com.br", "Brazil", "🇧🇷"),
        _store("ca", "ca", "Canada", "🇨🇦"),
        _store("eg", "eg", "Egypt", "🇪🇬"),
        _store("fr", "fr", "France", "🇫🇷"),
        _store("de", "de", "Germany", "🇩🇪"),
        _store("in", "in", "India", "🇮🇳"),
        _store("ie", "ie", "Ireland", "🇮🇪"),
        _store("it", "it", "Italy", "🇮🇹"),
        _store("jp", "co.jp", "Japan", "🇯🇵"),
        _store("mx", "com.mx", "Mexico", "🇲🇽"),
        _store("nl", "nl", "Netherlands", "🇳🇱"),
        _store("pl", "pl", "Poland", "🇵🇱"),
        _store("sa", "sa", "Saudi Arabia", "🇸🇦"),
        _store("sg", "sg", "Singapore", "🇸🇬"),
        _store("es", "es", "Spain", "🇪🇸"),
        _store("se", "se", "Sweden", "🇸🇪"),
        _store("tr", "com.tr", "Türkiye", "🇹🇷"),
        _store("ae", "ae", "United Arab Emirates", "🇦🇪"),
        _store("gb", "co.uk", "United Kingdom", "🇬🇧"),
    ]
}


@dataclass(frozen=True)
class Links:
    hardcover: str
    goodreads: str
    amazon: str
    amazon_label: str = "Amazon"  # how the card's link to Amazon reads
    title_site: str = "hardcover"  # where the server wants card titles to link; see title_url


HARDCOVER_BOOK = "https://hardcover.app/id/book/"
GOODREADS_BOOK = "https://www.goodreads.com/book/show/"


def hardcover_book_url(book_id: int) -> str:
    return f"{HARDCOVER_BOOK}{book_id}"


def hardcover_book_id(text: str) -> int | None:
    """The book that the first hardcover_book_url in `text` links to, if there is one."""
    match = re.search(re.escape(HARDCOVER_BOOK) + r"(\d+)", text)
    return int(match.group(1)) if match else None


def hardcover_search_url(query: str) -> str:
    return f"https://hardcover.app/search?q={quote_plus(query[:150])}"


def goodreads_search_url(query: str) -> str:
    return f"https://www.goodreads.com/search?q={quote_plus(query[:150])}"


def amazon_search_url(query: str, store: AmazonStore = US_STORE) -> str:
    return store.search_url(query)


def is_amazon_page(url: str) -> bool:
    """Whether a link to Amazon goes to a book's page, rather than to a search."""
    return "/dp/" in url


def title_and_author(book: Book) -> str:
    """What to search for when there is nothing better: "The Everlasting Alix E. Harrow"."""
    return " ".join([book.title, *book.author_names[:1]])


def pick_goodreads_id(editions: list[Edition], goodreads_ids: dict[int, str]) -> str | None:
    """Goodreads ID of the most popular edition that has one.

    `editions` must be ordered most popular first; `goodreads_ids` maps edition ID -> ID.
    """
    for edition in editions:
        if edition.id in goodreads_ids:
            return goodreads_ids[edition.id]
    return next(iter(goodreads_ids.values()), None)


def _amazon_edition(editions: list[Edition]) -> tuple[Edition, str] | None:
    """The edition pick_amazon_id goes by, with its ID."""
    for edition in editions:
        if edition.asin and not edition.is_audio:
            return edition, edition.asin
    for edition in editions:
        if edition.isbn_10:
            return edition, edition.isbn_10
    for edition in editions:
        if edition.asin:
            return edition, edition.asin
    return None


def pick_amazon_id(editions: list[Edition]) -> str | None:
    """An ID usable in amazon.com/dp/<id>: an ASIN, or a print edition's ISBN-10.

    Amazon uses a print book's ISBN-10 as its ASIN, so either works in the URL. A
    non-audio ASIN is preferred because Hardcover's most popular edition can be a
    foreign printing whose ISBN amazon.com may not stock, and an audiobook's ASIN lands
    on the Audible listing rather than the book.
    """
    picked = _amazon_edition(editions)
    return picked[1] if picked else None


def amazon_candidates(editions: list[Edition], store: AmazonStore) -> list[tuple[str, str]]:
    """The IDs to try on a store other than amazon.com, best first, each with where it came
    from: "local" or "usual".

    First the most popular edition Hardcover has for the store's country, since a
    traditionally published book often has a different ID in each country. Only one in
    the same language as the edition linked on amazon.com, though: elsewhere than the UK,
    Australia and so on, the local edition is usually a translation, and a card with the
    English title shouldn't link to that. Then the ID amazon.com gets (see
    pick_amazon_id), which works on most other stores too.
    """
    usual = _amazon_edition(editions)
    language = usual[0].language if usual else None
    language = language or next((e.language for e in editions if e.language), None)
    candidates: list[tuple[str, str]] = []
    for edition in editions:
        if (
            edition.country == store.country
            and not edition.is_audio
            and (edition.asin or edition.isbn_10)
            and (language is None or edition.language == language)
        ):
            candidates.append(("local", edition.asin or edition.isbn_10))
            break
    if usual and all(usual[1] != amazon_id for _, amazon_id in candidates):
        candidates.append(("usual", usual[1]))
    return candidates


def build_links(book: Book, editions: list[Edition], goodreads_ids: dict[int, str]) -> Links:
    """Direct links where Hardcover knows the IDs, search links otherwise.

    The Amazon link is to amazon.com; the bot swaps in another store's (see amazon.py).
    """
    name = title_and_author(book)

    goodreads_id = pick_goodreads_id(editions, goodreads_ids)
    isbn_13 = next((i for i in book.isbns if len(i) == 13), None)
    if goodreads_id:
        goodreads = f"{GOODREADS_BOOK}{goodreads_id}"
    elif isbn_13:
        # Goodreads redirects an ISBN search straight to the book page.
        goodreads = goodreads_search_url(isbn_13)
    else:
        goodreads = goodreads_search_url(name)

    amazon_id = pick_amazon_id(editions)
    amazon = US_STORE.page_url(amazon_id) if amazon_id else amazon_search_url(name)

    return Links(hardcover=hardcover_book_url(book.id), goodreads=goodreads, amazon=amazon)


def title_url(book: Book, links: Links) -> str:
    """Where a card's title links.

    Goodreads or Amazon if the server chose one (see settings.py): the same link the card
    has for that site, so a search when there is no page for the book.

    Otherwise Hardcover, unless its page lacks the cover or blurb. Then it is the book's
    page on Goodreads, or else on Amazon, which nearly always have both. With neither, it
    is the Goodreads search, which is likelier to turn up the cover and blurb than
    Hardcover's bare page.
    """
    if links.title_site == "goodreads":
        return links.goodreads
    if links.title_site == "amazon":
        return links.amazon
    if not book.is_incomplete:
        return links.hardcover
    if is_amazon_page(links.amazon) and not links.goodreads.startswith(GOODREADS_BOOK):
        return links.amazon
    return links.goodreads

import pytest

from bookbot.hardcover import Author, Book, SearchHit
from bookbot.lookup import author_match, find_book, is_same_title


def hit(book_id, title, author, tokens_dropped=0, users=0):
    book = Book(
        id=book_id, title=title, authors=[Author(id=book_id, name=author)], users_count=users
    )
    return SearchHit(book=book, tokens_dropped=tokens_dropped)


class FakeClient:
    """Returns canned hits keyed by (query, titles_only) and records the calls made.

    `authors` maps an author search to the authors it finds, and `books` an author's ID
    to their books.
    """

    def __init__(self, responses, authors=None, books=None):
        self.responses = responses
        self.authors = authors or {}
        self.books = books or {}
        self.calls = []

    async def search(self, query, *, titles_only=False, per_page=5):
        self.calls.append((query, titles_only))
        return self.responses.get((query, titles_only), [])

    async def search_authors(self, name, *, per_page=5):
        self.calls.append(("author", name))
        return self.authors.get(name, [])

    async def books_by_authors(self, author_ids):
        self.calls.append(("books by", author_ids))
        return [book for i in author_ids for book in self.books.get(i, [])]


@pytest.mark.parametrize(
    ("wanted", "names", "expected"),
    [
        ("Alix Harrow", ["Alix E. Harrow"], 2),
        ("tolkein", ["J.R.R. Tolkien"], 1),
        ("Andy Wier", ["Andy Weir"], 2),
        ("Octavia Butler", ["Octavia E. Butler"], 2),
        ("Austen", ["Jane Austen", "Fiona Stafford"], 1),
        ("Gabriel Garcia Marquez", ["Gabriel García Márquez"], 2),
        ("Stephen King", ["Neta Jackson"], 0),
        ("", ["Jane Austen"], 0),
        ("Jane Austen", [], 0),
    ],
)
def test_author_match(wanted, names, expected):
    assert author_match(wanted, names) == expected


@pytest.mark.parametrize(
    ("query", "title", "expected"),
    [
        ("everlasting", "The Everlasting", True),
        ("the everlasting", "Everlasting", True),
        ("Everlasting", "Everlasting", True),
        ("mistborn", "Mistborn: The Final Empire", True),
        ("forget me not garden", "Forget-Me-Not Garden", True),
        ("everlasting", "Tuck Everlasting", False),
        ("everlasting", "The Everlasting Man", False),
        ("the", "The", True),
        ("...", "The", False),
    ],
)
def test_is_same_title(query, title, expected):
    assert is_same_title(query, title) == expected


async def test_plain_query_takes_best_text_match():
    client = FakeClient(
        {("Dune", False): [hit(1, "Dune", "Frank Herbert", users=9), hit(2, "Dune 2", "X")]}
    )
    result = await find_book(client, "Dune")
    assert result.book.id == 1
    assert [b.id for b in result.alternatives] == [1, 2]
    assert client.calls == [("Dune", False), ("Dune", True)]


async def test_dropped_article_prefers_the_popular_book_with_that_title():
    client = FakeClient(
        {
            ("everlasting", False): [
                hit(1, "Everlasting", "Alyson Noël", users=91),
                hit(2, "Love Everlasting", "Tom King", users=21),
            ],
            ("everlasting", True): [
                hit(3, "The Everlasting", "Alix E. Harrow", users=971),
                hit(4, "Tuck Everlasting", "Natalie Babbitt", users=5000),
                hit(1, "Everlasting", "Alyson Noël", users=91),
            ],
        }
    )
    result = await find_book(client, "everlasting")
    assert result.book.id == 3
    assert [b.id for b in result.alternatives] == [3, 1, 2, 4]


async def test_same_title_does_not_override_a_more_popular_best_match():
    client = FakeClient(
        {
            ("hobbit", False): [
                hit(1, "The Hobbit, or There and Back Again", "J.R.R. Tolkien", users=12000)
            ],
            ("hobbit", True): [
                hit(2, "The Hobbit: An Unexpected Journey", "Jude Fisher", users=50)
            ],
        }
    )
    assert (await find_book(client, "hobbit")).book.id == 1


async def test_unhyphenated_query_matches_hyphenated_title():
    hits = [
        hit(1, "How to Survive a Summer", "Nick White", tokens_dropped=4),
        hit(2, "How to Plant a Forget-Me-Not Garden", "Ada Penrose", tokens_dropped=3),
    ]
    client = FakeClient({("how to plant a forget me not garden", False): hits})
    result = await find_book(client, "how to plant a forget me not garden")
    assert result.book.id == 2
    assert [b.id for b in result.alternatives] == [2]


async def test_by_author_picks_matching_author_not_top_hit():
    hits = [
        hit(1, "The Body", "Bill Bryson"),
        hit(2, "The Body", "Stephen King"),
        hit(3, "The Body Keeps the Score", "Bessel van der Kolk"),
    ]
    client = FakeClient({("The Body", True): hits})
    result = await find_book(client, "The Body by Stephen King")
    assert result.book.id == 2
    assert [b.id for b in result.alternatives] == [2, 1, 3]
    assert client.calls == [("The Body", True)]


async def test_full_name_match_beats_surname_only_match():
    hits = [hit(1, "Sleeping Beauties", "Owen King"), hit(2, "Sleeping Beauties", "Stephen King")]
    client = FakeClient({("Sleeping Beauties", True): hits})
    result = await find_book(client, "Sleeping Beauties by Stephen King")
    assert result.book.id == 2
    assert [b.id for b in result.alternatives] == [2, 1]


async def test_title_containing_by_falls_back_to_whole_query():
    client = FakeClient(
        {
            ("Stand", True): [hit(1, "The Stand", "Stephen King")],
            ("Stand by Me", False): [hit(2, "Stand by Me", "Neta Jackson")],
        }
    )
    result = await find_book(client, "Stand by Me")
    assert result.book.id == 2
    assert client.calls == [("Stand", True), ("Stand by Me", False), ("Stand by Me", True)]


async def test_stretched_matches_count_as_not_found():
    client = FakeClient({("zzzxq nonsense", False): [hit(1, "ZZZ", "Someone", tokens_dropped=1)]})
    result = await find_book(client, "zzzxq nonsense")
    assert result.book is None
    assert result.alternatives == []


async def test_stretched_match_with_another_number_is_not_found():
    # The engine dropped the "3" and found the series' other books.
    query = "the academy's conduit 3"
    client = FakeClient(
        {
            (query, False): [
                hit(1, "The Academy's Conduit 2", "Alex Prone", tokens_dropped=1),
                hit(2, "The Academy's Conduit: An Isekai Adventure", "Alex Prone", 1),
            ]
        }
    )
    result = await find_book(client, query)
    assert result.book is None


async def test_stretched_match_keeps_a_title_with_the_query_number():
    query = "the academys conduit 3"
    client = FakeClient(
        {(query, False): [hit(1, "The Academy's Conduit 3", "Alex Prone", tokens_dropped=1)]}
    )
    assert (await find_book(client, query)).book.id == 1


async def test_stretched_match_accepts_the_number_as_series_position():
    book = Book(id=1, title="Conduitt", series_name="Conduit", series_position=3.0)
    client = FakeClient({("conduit 3", False): [SearchHit(book=book, tokens_dropped=1)]})
    assert (await find_book(client, "conduit 3")).book.id == 1


def series_hit(book_id, title, position, tokens_dropped=1):
    book = Book(
        id=book_id, title=title, series_name="The Academy's Conduit", series_position=position
    )
    return SearchHit(book=book, tokens_dropped=tokens_dropped)


ACADEMY_SERIES = [
    series_hit(1, "The Academy's Conduit: An Isekai Adventure", 1.0),
    series_hit(2, "The Academy's Conduit 2", 2.0),
    series_hit(6, "The Academy's Conduit 6: An Isekai Adventure", 6.0),
]


@pytest.mark.parametrize(
    "query",
    [
        "the academy's conduit 1",
        "academy's conduit 1",
        "The Academy's Conduit book 1",
        "the academy's conduit #1",
        "the academys conduit vol. 1",
    ],
)
async def test_series_and_number_finds_the_book_at_that_place(query):
    # The first book's title has no 1 in it, so only its place in the series matches.
    client = FakeClient({(query, False): ACADEMY_SERIES})
    result = await find_book(client, query)
    assert result.book.id == 1
    assert [b.id for b in result.alternatives] == [1]


async def test_series_and_number_needs_the_series_name():
    query = "a different series 1"
    client = FakeClient({(query, False): ACADEMY_SERIES})
    assert (await find_book(client, query)).book is None


async def test_no_hits_is_not_found():
    result = await find_book(FakeClient({}), "New Book by Jane Doe")
    assert result.book is None


RENO = Author(id=7, name="Alex Reno")


def reno_book(book_id, title, users=0, position=None):
    return Book(
        id=book_id,
        title=title,
        authors=[RENO],
        users_count=users,
        series_name="Princess ot the Void" if position else None,
        series_position=position,
    )


RENO_BOOKS = [
    reno_book(3, "Some Other Book", users=50),
    reno_book(1, "Princess of the Void - Volume 1: Maekyon", users=16, position=1.0),
    reno_book(2, "Princess of the Void - Volume 2: Sykora", users=4, position=2.0),
]


async def test_a_book_missing_from_search_is_found_among_its_authors_books():
    client = FakeClient({}, authors={"Alex Reno": [RENO]}, books={7: RENO_BOOKS})
    result = await find_book(client, "Princess of the Void by Alex Reno")
    assert result.book.id == 1
    assert [b.id for b in result.alternatives] == [1, 2]
    assert client.calls[-2:] == [("author", "Alex Reno"), ("books by", [7])]


async def test_the_authors_books_are_matched_by_number_and_full_title():
    client = FakeClient({}, authors={"Alex Reno": [RENO]}, books={7: RENO_BOOKS})
    result = await find_book(client, "Princess of the Void 2 by Alex Reno")
    assert result.book.id == 2
    full = "Princess of the Void - Volume 1: Maekyon by Alex Reno"
    assert (await find_book(client, full)).book.id == 1


async def test_an_exact_title_goes_ahead_of_a_more_popular_longer_one():
    books = [reno_book(1, "Void Princess Returns", users=90), reno_book(2, "Void Princess")]
    client = FakeClient({}, authors={"Alex Reno": [RENO]}, books={7: books})
    result = await find_book(client, "Void Princess by Alex Reno")
    assert [b.id for b in result.alternatives] == [2, 1]


async def test_no_authors_book_by_that_title_is_not_found():
    client = FakeClient({}, authors={"Alex Reno": [RENO]}, books={7: RENO_BOOKS})
    assert (await find_book(client, "Princess of Dawn by Alex Reno")).book is None


async def test_authors_books_are_not_searched_for_another_author():
    other = Author(id=8, name="Alexandra Renfrew-Smith")
    client = FakeClient({}, authors={"Alex Reno": [other]}, books={8: RENO_BOOKS})
    assert (await find_book(client, "Princess of the Void by Alex Reno")).book is None
    assert ("books by", [8]) not in client.calls


async def test_authors_books_are_not_searched_when_the_search_finds_the_book():
    client = FakeClient(
        {("Dune", True): [hit(1, "Dune", "Frank Herbert")]},
        authors={"Frank Herbert": [Author(id=1, name="Frank Herbert")]},
    )
    assert (await find_book(client, "Dune by Frank Herbert")).book.id == 1
    assert client.calls == [("Dune", True)]


async def test_no_author_in_the_query_means_no_author_search():
    client = FakeClient({})
    assert (await find_book(client, "Princess of the Void")).book is None
    assert all(call[0] != "author" for call in client.calls)

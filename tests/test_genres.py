import pytest

from bookbot.genres import english_genres


@pytest.mark.parametrize(
    "genre",
    ["超常現象", "Liebeskomödie", "Paranormale", "commedia romantica", " TV e videogiochi"],
)
def test_genres_in_other_languages_are_left_out(genre):
    assert english_genres([genre]) == []


def test_english_genres_are_kept_in_order():
    genres = ["Paranormal", "Children’s", "Manga", "Science Fiction & Fantasy", "20th Century"]
    assert english_genres(genres) == genres

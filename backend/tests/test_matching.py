import pytest

from app.domain.matching import best_edition, best_first, is_same_book, is_same_title
from app.services.book_service import BookService
from tests.conftest import FakeBookRepository, FakeSearchClient, make_book


@pytest.mark.parametrize("title, authors, wanted, author", [
    ("Dune", ["Frank Herbert"], "Dune", "Frank Herbert"),
    ("The Hobbit, Or, There and Back Again", ["John Ronald Reuel Tolkien"], "The Hobbit", "J.R.R. Tolkien"),
    ("Sapiens", ["Yuval Noah Harari"], "Sapiens: A Brief History of Humankind", "Yuval Noah Harari"),
    ("Harry Potter and the Sorcerer’s Stone", ["J.K. Rowling"], "Harry Potter and the Sorcerer's Stone", "J. K. Rowling"),
    ("One Hundred Years of Solitude", ["Gabriel Garcia Marquez"], "One Hundred Years of Solitude", "Gabriel García Márquez"),
    ("Good Omens", ["Terry Pratchett", "Neil Gaiman"], "Good Omens", "Neil Gaiman"),
    ("The Fellowship of the Ring (The Lord of the Rings, Book 1)", ["J. R. R. Tolkien"], "The Lord of the Rings: The Fellowship of the Ring", "J.R.R. Tolkien"),
    ("The Immortals of Meluha", ["Amish"], "The Immortals of Meluha", "Amish Tripathi"),
    ("Dune", ["Frank Herbert"], "Dune", None),
    ("Dune", [], "Dune", "Frank Herbert"),
])
def test_the_same_book_matches_across_editions(title, authors, wanted, author):
    assert is_same_book(make_book(title=title, authors=authors), wanted, author)


@pytest.mark.parametrize("title, authors, wanted, author", [
    ("Dune", ["Kevin J. Anderson"], "Dune", "Frank Herbert"),
    ("Wings of Fire", ["Tui T. Sutherland"], "Wings of Fire", "A.P.J. Abdul Kalam"),
    ("Dune Study Guide", ["SuperSummary"], "Dune", "Frank Herbert"),
    ("Dunes of the Sahara", ["Frank Herbert"], "Dune", "Frank Herbert"),
    ("Children of Dune", ["Frank Herbert"], "Dune", "Frank Herbert"),
    ("Foundation and Empire", ["Isaac Asimov"], "Foundation", "Isaac Asimov"),
    ("Dune", ["Frank Herbert"], "", "Frank Herbert"),
])
def test_a_different_book_does_not(title, authors, wanted, author):
    assert not is_same_book(make_book(title=title, authors=authors), wanted, author)


@pytest.mark.parametrize("one, other", [
    ("The Hobbit", "the hobbit"),
    ("Sapiens", "Sapiens: A Brief History of Humankind"),
    ("The Fellowship of the Ring", "The Fellowship of the Ring (The Lord of the Rings, Book 1)"),
    ("Harry Potter and the Sorcerer’s Stone", "Harry Potter and the Sorcerer's Stone"),
    ("The Da Vinci Code", "Da Vinci Code"),
    ("Moby-Dick", "Moby Dick"),
    ("Angels & Demons", "Angels and Demons"),
    ("Sapiens [Tenth Anniversary Edition]", "Sapiens"),
    ("Rich Dad Poor Dad - What the Rich Teach Their Kids", "Rich Dad Poor Dad"),
])
def test_the_same_title_matches_with_or_without_its_subtitle(one, other):
    assert is_same_title(one, other) and is_same_title(other, one)


@pytest.mark.parametrize("one, other", [
    ("Dune", "Dune Messiah"),
    ("Foundation", "Foundation and Empire"),
    ("It", "The Hobbit"),
    ("Her", "Neverwhere"),
    ("A", "The"),
    ("The Lord of the Rings: The Two Towers", "The Lord of the Rings: The Return of the King"),
    ("", ""),
])
def test_different_titles_do_not(one, other):
    assert not is_same_title(one, other) and not is_same_title(other, one)


def _edition(name, pages, cover=None, title="The White Tiger"):
    return make_book(title=title, google_books_id=name, page_count=pages, thumbnail_url=cover)


@pytest.mark.parametrize("editions, chosen", [
    ([("first", 276), ("second", 321)], "first"),
    ([("booklet", 16), ("novel", 276), ("hardback", 321)], "novel"),
    ([("summary", 34), ("book", 229)], "book"),
    ([("no length", 0), ("full", 276)], "full"),
    ([("no length", 0), ("none either", 0)], "no length"),
])
def test_the_best_edition_has_a_likely_length(editions, chosen):
    books = [_edition(name, pages) for name, pages in editions]
    assert best_edition(books, "The White Tiger").google_books_id == chosen


def test_the_best_edition_has_the_title_that_was_asked_for():
    graphic = _edition("graphic", 248, title="Sapiens: A Graphic History")
    plain = _edition("plain", 443, title="Sapiens")

    assert best_edition([graphic, plain], "Sapiens").google_books_id == "plain"


def test_an_edition_without_a_cover_borrows_one():
    plain, covered = _edition("plain", 288), _edition("covered", 0, cover="https://x/c.jpg")

    best = best_edition([plain, covered], "The White Tiger")

    assert (best.google_books_id, best.thumbnail_url) == ("plain", "https://x/c.jpg")
    assert plain.thumbnail_url is None


def test_a_borrowed_cover_comes_from_a_book_with_the_same_title():
    translation = _edition("hindi", 288, cover="https://x/hindi.jpg", title="The White Tiger - Hindi")
    booklet = _edition("booklet", 16, cover="https://x/english.jpg")
    novel = _edition("novel", 321)

    best = best_edition([translation, booklet, novel], "The White Tiger")

    assert (best.google_books_id, best.thumbnail_url) == ("novel", "https://x/english.jpg")


FOUND = [
    "Summary of Atomic Habits",
    "Analysis of James Clear's Atomic Habits",
    "Tiny Habits",
    "Atomic Habits",
    "Technical Analysis of the Financial Markets",
]


@pytest.mark.parametrize("query, order", [
    ("atomic habits", [3, 2, 4, 0, 1]),
    ("books about habits", [2, 3, 4, 0, 1]),
    ("summary of atomic habits", [0, 1, 2, 3, 4]),
])
def test_the_book_comes_before_the_books_about_it(query, order):
    found = best_first([make_book(title=title) for title in FOUND], query)
    assert [book.title for book in found] == [FOUND[place] for place in order]


async def test_find_skips_results_that_are_another_book():
    guide = make_book(title="Dune Study Guide", authors=["SuperSummary"])
    dune = make_book(title="Dune", authors=["Frank Herbert"])
    repo = FakeBookRepository()
    service = BookService(repo, FakeSearchClient([guide, dune]), intelligence=None)

    assert (await service.find("Dune", "Frank Herbert")).id == dune.id
    assert await service.find("Foundation", "Isaac Asimov") is None
    assert repo._books == {}

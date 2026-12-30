import pytest

from app.domain.matching import is_same_title, is_same_work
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
])
def test_the_same_work_matches_across_editions(title, authors, wanted, author):
    assert is_same_work(make_book(title=title, authors=authors), wanted, author)


@pytest.mark.parametrize("title, authors, wanted, author", [
    ("Dune", ["Kevin J. Anderson"], "Dune", "Frank Herbert"),
    ("Dune Study Guide", ["SuperSummary"], "Dune", "Frank Herbert"),
    ("Dunes of the Sahara", ["Frank Herbert"], "Dune", "Frank Herbert"),
    ("Children of Dune", ["Frank Herbert"], "Dune", "Frank Herbert"),
    ("Dune", ["Frank Herbert"], "Dune", ""),
    ("Dune", ["Frank Herbert"], "", "Frank Herbert"),
    ("Dune", [], "Dune", "Frank Herbert"),
])
def test_a_different_work_does_not(title, authors, wanted, author):
    assert not is_same_work(make_book(title=title, authors=authors), wanted, author)


@pytest.mark.parametrize("one, other", [
    ("The Hobbit", "the hobbit"),
    ("Sapiens", "Sapiens: A Brief History of Humankind"),
    ("The Fellowship of the Ring", "The Fellowship of the Ring (The Lord of the Rings, Book 1)"),
    ("Harry Potter and the Sorcerer’s Stone", "Harry Potter and the Sorcerer's Stone"),
])
def test_the_same_title_matches_with_or_without_its_subtitle(one, other):
    assert is_same_title(one, other) and is_same_title(other, one)


@pytest.mark.parametrize("one, other", [
    ("Dune", "Dune Messiah"),
    ("Foundation", "Foundation and Empire"),
    ("The Lord of the Rings: The Two Towers", "The Lord of the Rings: The Return of the King"),
    ("", ""),
])
def test_different_titles_do_not(one, other):
    assert not is_same_title(one, other) and not is_same_title(other, one)


async def test_find_skips_results_that_are_another_work():
    guide = make_book(title="Dune Study Guide", authors=["SuperSummary"])
    dune = make_book(title="Dune", authors=["Frank Herbert"])
    repo = FakeBookRepository()
    service = BookService(repo, FakeSearchClient([guide, dune]), intelligence=None)

    assert await service.find("Dune", "Frank Herbert") is dune
    assert await service.find("Foundation", "Isaac Asimov") is None
    assert repo._books == {}


async def test_find_prefers_an_edition_with_a_cover():
    plain, covered = (
        make_book(title="Three Men in a Boat", authors=["Jerome K. Jerome"]) for _ in range(2)
    )
    covered.thumbnail_url = "https://books.example/cover.jpg"
    search = FakeSearchClient([plain, covered])
    service = BookService(FakeBookRepository(), search, intelligence=None)

    assert await service.find("Three Men in a Boat", "Jerome K. Jerome") is covered

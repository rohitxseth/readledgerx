import unicodedata

from app.schemas.models import Book


def _words(text: str) -> list[str]:
    letters = unicodedata.normalize("NFKD", text.casefold())
    return "".join(
        char if char.isalnum() else " "
        for char in letters
        if not unicodedata.combining(char)
    ).split()


def is_same_work(book: Book, title: str, author: str) -> bool:
    found = _words(book.title)
    surname = _words(author)[-1:]
    return bool(surname and surname[0] in _words(" ".join(book.authors))) and any(
        part and found[: len(part)] == part for part in map(_words, title.split(":"))
    )

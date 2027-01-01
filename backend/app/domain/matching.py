import unicodedata

from app.schemas.models import Book


def _words(text: str) -> list[str]:
    letters = unicodedata.normalize("NFKD", text.casefold())
    return "".join(
        char if char.isalnum() else " "
        for char in letters
        if not unicodedata.combining(char)
    ).split()


def _title_and_main_part(title: str) -> tuple[list[str], list[str]]:
    main_part, _, _ = title.replace("(", ":").partition(":")
    return _words(title), _words(main_part)


def is_same_title(one: str, other: str) -> bool:
    full, main = _title_and_main_part(one)
    other_full, other_main = _title_and_main_part(other)
    return bool(full) and (full in (other_full, other_main) or main == other_full)


def shared_words(one: str, other: str) -> int:
    return len(set(_words(one)) & set(_words(other)))


def is_same_work(book: Book, title: str, author: str) -> bool:
    found = _words(book.title)
    surname = _words(author)[-1:]
    return bool(surname and surname[0] in _words(" ".join(book.authors))) and any(
        part and found[: len(part)] == part for part in map(_words, title.split(":"))
    )

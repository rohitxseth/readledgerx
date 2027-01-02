import re
import unicodedata
from statistics import median

from app.schemas.models import Book

_ARTICLES = {"a", "an", "the"}
_SUBTITLE = re.compile(r"[:(\[]|\s[-–—]\s|[,;] or\b", re.IGNORECASE)
_ABOUT_A_BOOK = re.compile(
    r"^analysis\b|\b(summary|study guide|workbook|key takeaways|book review)\b",
    re.IGNORECASE,
)


def _words(text: str) -> list[str]:
    letters = unicodedata.normalize("NFKD", text.casefold().replace("&", " and "))
    return "".join(
        char if char.isalnum() else " "
        for char in letters
        if not unicodedata.combining(char)
    ).split()


def _key(title: str) -> str:
    first, *rest = _words(title) or [""]
    return "".join(rest if rest and first in _ARTICLES else [first, *rest])


def _names(title: str) -> list[str]:
    return [_key(part) for part in (title, *_SUBTITLE.split(title, maxsplit=1))]


def main_part(title: str) -> str:
    return _SUBTITLE.split(title, maxsplit=1)[0].strip() or title


def is_same_title(one: str, other: str) -> bool:
    return any(
        name and name == other_name and (place != other_place or place == 0)
        for place, name in enumerate(_names(one))
        for other_place, other_name in enumerate(_names(other))
    )


def shared_names(one: str, other: str) -> int:
    names = {word for word in _words(one) if len(word) > 1}
    return len(names & set(_words(other)))


def is_same_book(book: Book, title: str, author: str | None = None) -> bool:
    authors = " ".join(book.authors)
    same_author = not author or not authors or shared_names(author, authors) > 0
    return same_author and is_same_title(book.title, title)


def best_edition(editions: list[Book], title: str) -> Book | None:
    if not editions:
        return None

    def is_renamed(book: Book) -> bool:
        return _key(book.title) != _key(title)

    usual = median([book.page_count for book in editions if book.page_count] or [0])
    likely = [book for book in editions if usual / 2 <= book.page_count <= usual * 2]
    best = min(likely, key=is_renamed)
    others = sorted([*likely, *editions], key=is_renamed)
    covers = (book.thumbnail_url for book in (best, *others))
    return best.model_copy(update={"thumbnail_url": next(filter(None, covers), None)})


def best_first(books: list[Book], query: str) -> list[Book]:
    def place(book: Book) -> int:
        if is_same_title(book.title, query):
            return 0
        named = f"{book.title} {book.subtitle or ''}"
        return 2 if _ABOUT_A_BOOK.search(named) else 1

    return books if _ABOUT_A_BOOK.search(query) else sorted(books, key=place)

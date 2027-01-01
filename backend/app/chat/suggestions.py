import re
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime
from math import ceil
from statistics import median_low
from typing import Self
from uuid import UUID

from app.chat import ui
from app.domain.matching import is_same_title, shared_words
from app.schemas.models import Book, BookProgress, ReadingStats
from app.services.reading_service import PACE_DAYS, ReadingService

Chip = str | dict
Chips = list[Chip] | Callable[[str], list[Chip]]

_DEFAULT_PAGES = 20
_STILL_READING_DAYS = 7
_LONG_BOOK = 400
_FASTEST_PACE = 100
_MAX_NAME = 26

_NEXT = "What should I read next?"
_ABOUT = "What's it about?"
_WHICH = "Which one should I start with?"
_DIFFERENT = "Something different"
_SEARCH = "Search books"
_SEARCH_AGAIN = "Search for another book"
_LOG = "Log pages"
_LOG_ANOTHER = "Log another book"

_THIS_WEEK = ui.button(
    "How many pages this week?", "reading_stats", {"period": "this_week"}
)
_SHOW = ui.button("Show my progress", "show_progress", {"basis": "asked_to_see"})
_SHOW_ALL = {**_SHOW, "label": "Show all my books"}
_UNDO = ui.button("Undo that", "undo_last_log", {})

_OFFER = re.compile(
    r"(^|[^\w\s]\s*)((do you )?want me to|would you like me to|should I|shall I)\b[^?]*\?$",
    re.IGNORECASE,
)
_YES_OR_NO = ["Yes, please", "No, thanks"]

AFTER_ERROR = ["Try again", "Help"]
AFTER_REMOVAL = [_UNDO, _SHOW, _NEXT]
AFTER_EMPTY_SEARCH = [_SEARCH_AGAIN, _NEXT]

_NEW_READER = ["I'm reading Atomic Habits", _SEARCH, _NEXT, "Help"]
_NEW_TASTE = ["A gripping thriller", "Something funny", "I'm reading Atomic Habits"]
_NEW_SEARCH = ["A sci-fi classic", "A good book by Agatha Christie"]
TOPICS = [
    "A good book about stoicism",
    "A mystery I can't put down",
    "A good book about space",
    "A good book about Indian history",
    "A short classic",
    "A good memoir",
    "A good book about habits",
]

_NEXT_PERIOD = {
    "today": "this_week",
    "yesterday": "this_week",
    "this_week": "last_week",
    "last_week": "this_month",
    "this_month": "last_month",
    "last_month": "this_year",
    "this_year": "all_time",
    "all_time": "this_week",
}


def _main_part(title: str) -> str:
    return re.split(r"[:(]|[,;] or\b", title, flags=re.IGNORECASE)[0].strip() or title


def _name(title: str) -> str:
    for name in (title, _main_part(title)):
        if len(name) <= _MAX_NAME:
            return name
    return name[:_MAX_NAME].rsplit(" ", 1)[0].rstrip(" ,;-") + "…"


def _titles_in(reply: str) -> list[str]:
    titles = re.findall(r"(?<!\*)\*([^*]+)\*(?!\*)", reply)
    return [title for title in titles if re.search(r"[a-z0-9]", title, re.IGNORECASE)]


def _meant(title: str, reply: str, books: list[Book]) -> Book | None:
    return max(
        (book for book in books if is_same_title(book.title, title)),
        key=lambda book: shared_words(" ".join(book.authors), reply),
        default=None,
    )


def _named_in(reply: str, books: list[Book]) -> list[Book]:
    named = {}
    for title, _ in Counter(_titles_in(reply)).most_common():
        if book := _meant(title, reply, books):
            named.setdefault(_main_part(book.title).casefold(), book)
    return list(named.values())


def _ref(book: Book | BookProgress) -> dict:
    return {"book_title": book.title, "google_books_id": book.google_books_id}


def _pages_left(book: BookProgress) -> int:
    return max(0, book.total_pages - book.pages_read)


def _days_since(book: BookProgress) -> int:
    return (datetime.now(UTC).date() - book.last_read_date.date()).days


def _read_today(book: BookProgress) -> bool:
    return book.pages_read > 0 and _days_since(book) <= 0


def _read(label: str, book: Book | BookProgress, **amount) -> dict:
    payload = {"basis": "read_it", **_ref(book), "date": "today", **amount}
    return ui.button(label, "log_reading", payload)


def _finished(book: BookProgress) -> dict:
    return _read(f"I finished {_name(book.title)}", book, action="set", percentage=100)


def _track(label: str, ref: dict) -> dict:
    return ui.button(label, "start_tracking", {"basis": "asked_to_add", **ref})


def _add(book: Book) -> dict:
    return _track(f"Track {_name(book.title)}", _ref(book))


def _something_like(title: str) -> str:
    return f"Something like {_name(title)}"


def _another_by(book: Book | BookProgress) -> list[Chip]:
    return [
        f"Another good book by {_name(name.title() if name.isupper() else name)}"
        for name in book.authors[:1]
    ]


def _when_finished(book: BookProgress, name: str = "it") -> list[Chip]:
    has_a_pace = book.pages_read > 0 and _days_since(book) < PACE_DAYS
    if not has_a_pace or not _pages_left(book):
        return []
    return [ui.button(f"When will I finish {name}?", "reading_stats", _ref(book))]


def _faster(stats: ReadingStats) -> list[Chip]:
    if not stats.forecast:
        return []
    pace = 10 * ceil((stats.forecast.pages_per_day + 5) / 10)
    if pace >= min(stats.forecast.pages_left, _FASTEST_PACE + 1):
        return []
    label = f"What if I read {pace} pages a day?"
    payload = {**_ref(stats.progress), "pages_per_day": pace}
    return [ui.button(label, "reading_stats", payload)]


class Suggestions:
    @classmethod
    async def for_reader(cls, user_id: UUID, service: ReadingService) -> Self:
        reading = await service.get_all_progress(user_id)
        return cls(reading, await service.get_usual_pages(user_id))

    def __init__(self, reading: list[BookProgress], usual_pages: dict[UUID, int]):
        self.reading = reading
        self._usual_pages = usual_pages
        self._typical = median_low(usual_pages.values() or [_DEFAULT_PAGES])
        unfinished = [book for book in reading if _pages_left(book)]
        self._unfinished = sorted(unfinished, key=lambda book: not book.pages_read)

    def opening(self) -> list[Chip]:
        if not self.reading:
            return _NEW_READER
        if not self._unfinished:
            return [_NEXT, _THIS_WEEK, _SHOW, _SEARCH]
        book = self._unfinished[0]
        finish = _when_finished(book, _name(book.title))
        return [self._log(book), *finish, _THIS_WEEK, _NEXT, _SHOW]

    def anytime(self) -> list[Chip]:
        logged = self._unfinished and _read_today(self._unfinished[0])
        return self.opening()[1:] if logged else self.opening()

    def search_ideas(self) -> list[Chip]:
        topic = TOPICS[datetime.now(UTC).toordinal() % len(TOPICS)]
        if not self.reading:
            return [*_NEW_SEARCH, topic]
        latest, *others = self.reading
        favourite = max(others or [latest], key=lambda book: book.pages_read)
        return [*_another_by(latest), _something_like(favourite.title), topic]

    def books_to_log(self) -> list[Chip]:
        not_today = [book for book in self._unfinished if not _read_today(book)]
        return [self._log(book, "") for book in not_today or self._unfinished]

    def pages_to_log(self, book: Book, date: str | None) -> list[Chip]:
        progress = self._tracked(book)
        if progress and not _pages_left(progress):
            return self.about(progress)
        left = _pages_left(progress) if progress else book.page_count
        usual = max(10, self._usual(book.id))
        amounts = [
            _read(f"{pages} pages", book, pages=pages, date=date or "today")
            for pages in (max(5, usual - 10), usual, usual + 10)
            if pages < left
        ]
        return [*amounts, _finished(progress)] if progress else amounts

    def about(self, book: BookProgress, name: str = "it") -> list[Chip]:
        if not _pages_left(book):
            return [_NEXT, *_another_by(book), _SHOW_ALL]
        return [*self._log_today(book), *_when_finished(book, name), _SHOW_ALL, _NEXT]

    def after_log(self, book: BookProgress) -> list[Chip]:
        if not _pages_left(book):
            return [_NEXT, _UNDO, *_another_by(book)]
        others = [b for b in self._unfinished if b.book_id != book.book_id]
        due = any(0 < _days_since(b) <= _STILL_READING_DAYS for b in others)
        return [*_when_finished(book), _UNDO, _LOG_ANOTHER if due else _THIS_WEEK]

    def after_failed_log(self, book: Book) -> list[Chip]:
        progress = self._tracked(book)
        if progress and _pages_left(progress):
            return [_finished(progress), _SHOW]
        return self.about(progress) if progress else self.anytime()

    def after_undo(self, book: BookProgress | None) -> list[Chip]:
        return self.about(book) if book else [_NEXT, _SEARCH, _SHOW]

    def after_tracking(self, book: BookProgress) -> list[Chip]:
        pages = self._usual(book.book_id)
        label = f"How long at {pages} pages a day?"
        at_this_pace = {**_ref(book), "pages_per_day": pages}
        how_long = ui.button(label, "reading_stats", at_this_pace)
        return [self._log(book), how_long, _UNDO]

    def after_books(self, books: list[BookProgress]) -> list[Chip]:
        unfinished = [book for book in books if _pages_left(book)]
        log = [_LOG] if len(unfinished) > 1 else map(self._log, unfinished)
        return [*log, _NEXT, _SEARCH]

    def after_stats(self, stats: ReadingStats) -> list[Chip]:
        if not self.reading:
            return _NEW_READER
        if book := stats.progress:
            if not _pages_left(book):
                return self.about(book)
            return [*_faster(stats), *self._log_today(book), _SHOW, _NEXT]
        period = _NEXT_PERIOD[stats.period]
        name = period.replace("_", " ")
        label = "And in total?" if period == "all_time" else f"How about {name}?"
        chips = [ui.button(label, "reading_stats", {"period": period})]
        for book in self._unfinished[:1]:
            chips += _when_finished(book, _name(book.title))
        return [*chips, _NEXT, _SHOW]

    def after_search(self, books: list[Book], reply: str) -> list[Chip]:
        new = [book for book in books if not self._find(book.title)]
        if not new:
            return self.about(self._find(books[0].title))
        book, *others = _named_in(reply, new) or new
        if others:
            return [_WHICH, _add(book), _SEARCH_AGAIN]
        return [_add(book), _ABOUT, *_another_by(book)]

    def after_listing(self, books: list[Book], reply: str) -> list[Chip]:
        book, *others = _named_in(reply, books) or books
        return [_add(book), _WHICH if others else _ABOUT, _DIFFERENT]

    def after_recommending(self, book: Book) -> list[Chip]:
        detail = "Something shorter" if book.page_count > _LONG_BOOK else _ABOUT
        return [_track("Add to my books", _ref(book)), detail, _DIFFERENT]

    def after_talking(
        self, reply: str, on_screen: list[str], found: list[dict]
    ) -> list[Chip]:
        if _OFFER.search(reply):
            return _YES_OR_NO
        titles = _titles_in(reply)
        if len(on_screen) == 1 or not titles:
            titles += on_screen[:1]
        shown = [Book.model_validate(book) for book in found]
        for title in titles:
            if not self._find(title, shortened=True):
                book = _meant(title, reply, shown)
                ref = _ref(book) if book else {"book_title": title}
                track = _track(f"Track {_name(title)}", ref)
                return [track, _something_like(title), _NEXT]
        if not titles:
            return self.anytime() if self.reading else _NEW_TASTE
        book = self._find(titles[0], shortened=True)
        return self.about(book, "it" if len(set(titles)) == 1 else _name(book.title))

    def untracked(self, book: Book) -> list[Chip]:
        return [_track("Start tracking it", _ref(book)), _ABOUT, _SHOW]

    def not_found(self, title: str | None) -> list[Chip]:
        if not title:
            return self.books_to_log() or self.anytime()
        search = {"basis": "asked_to_find", "query": title}
        label = f"Search for {_name(title)}"
        return [ui.button(label, "search_books", search), _SEARCH_AGAIN, _NEXT]

    def not_saved(self, basis: str, ref: dict, found: list[dict]) -> list[Chip]:
        if basis == "considering":
            if book := self._find(ref["book_title"] or ""):
                return self.about(book)
            return [_track("Yes, add it", ref), _ABOUT, _NEXT]
        if basis == "gave_up":
            remove = {"basis": "correction", "action": "remove", **ref}
            return [ui.button("Yes, remove it", "log_reading", remove), "No, keep it"]
        if basis == "no_such_position":
            return [*map(_add, map(Book.model_validate, found[:2])), _SEARCH_AGAIN]
        return []

    def _usual(self, book_id: UUID) -> int:
        return self._usual_pages.get(book_id, self._typical)

    def _log(self, book: BookProgress, opening: str = "I read ") -> dict:
        pages = self._usual(book.book_id)
        if pages >= _pages_left(book):
            return _finished(book)
        label = f"{opening}{pages} pages of {_name(book.title)}"
        return _read(label, book, pages=pages)

    def _log_today(self, book: BookProgress) -> list[Chip]:
        return [] if _read_today(book) else [self._log(book)]

    def _tracked(self, book: Book) -> BookProgress | None:
        return next((b for b in self.reading if b.book_id == book.id), None)

    def _find(self, title: str, shortened: bool = False) -> BookProgress | None:
        for book in self.reading:
            names = (book.title, _main_part(book.title))
            if any(is_same_title(name, title) for name in names) or (
                shortened and book.title.casefold().startswith(f"{title.casefold()} ")
            ):
                return book
        return None

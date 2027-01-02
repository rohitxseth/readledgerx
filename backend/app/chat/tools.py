import asyncio
import logging
import re
from datetime import UTC, date, datetime, timedelta
from functools import partial
from typing import get_args

from app.chat import ui
from app.chat.suggestions import (
    AFTER_EMPTY_SEARCH,
    AFTER_ERROR,
    AFTER_REMOVAL,
    Chips,
    which_entry,
)
from app.core.dependencies import get_book_service, get_reading_service
from app.core.exceptions import (
    BookResolutionError,
    BusinessLogicError,
    DomainException,
    ExternalServiceError,
    UnclearEntryError,
)
from app.domain.matching import is_same_title
from app.schemas.models import (
    Book,
    EntryRef,
    Forecast,
    LogAction,
    LoggedEntry,
    ProgressFilter,
    ProgressSort,
    ReadingStats,
    StatsPeriod,
)
from app.services.book_service import BookService

logger = logging.getLogger(__name__)


class TryAgain(Exception):
    pass


_LISTED_ID = {
    "type": "string",
    "description": "The id beside the book, when they pick one from a list on screen.",
}

_AUTHOR = {
    "type": "string",
    "description": "Who wrote it. Leave it empty only if you don't know.",
}

_NOT_SAVED = {
    "plan_or_opinion": "Nothing was saved, because you haven't said how far you read.",
    "someone_else": "Nothing was saved, because only your own reading is tracked.",
    "gave_up": "Nothing was removed. Do you want it off your list?",
    "considering": "Nothing was added. Do you want it on your list?",
    "no_such_position": "Nothing was added. That list is shorter than that, so which book?",
}

LOG_READING_DEF = {
    "type": "function",
    "function": {
        "name": "log_reading",
        "description": (
            "Save this person's own reading, or correct what was saved. Starts "
            "tracking the book if needed."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "basis": {
                    "type": "string",
                    "enum": [
                        "read_it",
                        "correction",
                        "plan_or_opinion",
                        "someone_else",
                        "gave_up",
                    ],
                    "description": (
                        "What they told you. 'read_it': they read these pages, "
                        "reached this point or finished, alone or with someone, "
                        "whatever they thought of it. "
                        "'correction': they want what was saved changed or removed, or "
                        "say that it was wrong, as in 'no, I read...'. "
                        "'plan_or_opinion': they mean to read it, or only praise or "
                        "rate it. 'someone_else': only another person read it. "
                        "'gave_up': they are dropping a book, but haven't asked you to "
                        "remove it or said yes to that."
                    ),
                },
                "book_title": {
                    "type": "string",
                    "description": (
                        "Title of the book. If they logged the wrong book, the right one."
                    ),
                },
                "author": _AUTHOR,
                "google_books_id": _LISTED_ID,
                "action": {
                    "type": "string",
                    "enum": list(get_args(LogAction)),
                    "description": (
                        "'add' for pages just read (the default). 'set' for where "
                        "they are now, or to correct it: on_page, a percentage, or "
                        "100 percent when they finished it. 'replace' when what they "
                        "just logged, added or removed had the wrong number of pages or "
                        "book, even a finished one: repeat that entry with the right "
                        "ones, and the same number if only the book was wrong. Also "
                        "'replace' when an earlier entry was wrong, with was_pages and "
                        "was_date to say which. Pages of another book are a new entry, "
                        "so 'add'. 'delete_entry' to take out one entry that isn't the "
                        "last, with was_pages and was_date to say which. "
                        "'reduce' to take pages off, but 'replace' if they change how "
                        "many you just took off. 'remove' to stop tracking the book and "
                        "drop everything logged for it, never just one entry."
                    ),
                },
                "pages": {
                    "type": "integer",
                    "description": (
                        "How many they read, from what they said. Leave it out if they "
                        "never gave a number, and they will be asked."
                    ),
                },
                "on_page": {
                    "type": "integer",
                    "description": (
                        "Instead of pages, when they say which page they are on."
                    ),
                },
                "percentage": {"type": "number"},
                "pages_left": {
                    "type": "integer",
                    "description": "Instead of pages, when they say how many are left.",
                },
                "date": {
                    "type": "string",
                    "description": (
                        "The day they read it: 'today', 'yesterday', which is also "
                        "last night, '2 days ago' and so on, or any other day as "
                        "YYYY-MM-DD."
                    ),
                },
                "was_pages": {
                    "type": "integer",
                    "description": (
                        "Only for a correction: how many pages the wrong entry has now, "
                        "from what they say or logged before."
                    ),
                },
                "was_date": {
                    "type": "string",
                    "description": (
                        "Only for a correction: the day the wrong entry has now, "
                        "written like date. Leave it out if they never said."
                    ),
                },
            },
            "required": ["basis", "book_title", "author", "date"],
        },
    },
}

SEARCH_BOOKS_DEF = {
    "type": "function",
    "function": {
        "name": "search_books",
        "description": (
            "Search for an author, title, genre or topic the user named, and list what "
            "is found. When they want ideas for what to read, or a good book by someone "
            "or about something, use recommend_books instead. When they ask about a book, "
            "answer from what you know."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "basis": {
                    "type": "string",
                    "enum": ["asked_to_find", "asked_how_long", "asked_about_a_book"],
                    "description": (
                        "What they told you. 'asked_to_find': they want to find or see "
                        "books. 'asked_how_long': they want to know how many pages a "
                        "book has. 'asked_about_a_book': they want to know something "
                        "else about a book, such as what it is about or if it is any "
                        "good."
                    ),
                },
                "query": {
                    "type": "string",
                    "description": "An author, a genre, a topic or one book's title.",
                },
                "search_by": {"type": "string", "enum": ["title", "author"]},
                "author": {
                    "type": "string",
                    "description": (
                        "When the query is one book's title, who wrote the "
                        "best-known book with that title, even if they didn't say. "
                        "Leave it empty for anything else, such as a series or a "
                        "title that several well-known books share."
                    ),
                },
            },
            "required": ["basis", "query", "author"],
        },
    },
}

SHOW_PROGRESS_DEF = {
    "type": "function",
    "function": {
        "name": "show_progress",
        "description": (
            "Put cards for their books on screen: a cover and a progress bar each. "
            "Only when they ask to see, show or list their books. A question about "
            "their reading, such as 'what am I reading?' or 'how far am I in this "
            "one?', needs words, not cards."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "basis": {
                    "type": "string",
                    "enum": ["asked_to_see", "asked_a_question"],
                    "description": (
                        "What they told you. 'asked_to_see': they want to look at their "
                        "books. 'asked_a_question': words are enough to answer them."
                    ),
                },
                "book_title": {
                    "type": "string",
                    "description": "Only when they ask to see one book.",
                },
                "filter": {
                    "type": "string",
                    "enum": list(get_args(ProgressFilter)),
                    "description": "Only show books in this state.",
                },
                "sort_by": {
                    "type": "string",
                    "enum": list(get_args(ProgressSort)),
                    "description": "Show the highest first by this measure.",
                },
                "limit": {
                    "type": "integer",
                    "description": "Show at most this many books.",
                },
            },
            "required": ["basis"],
        },
    },
}

START_TRACKING_DEF = {
    "type": "function",
    "function": {
        "name": "start_tracking",
        "description": (
            "Start tracking a book the user has not logged before. If the user "
            "mentions pages they have already read, prefer log_reading — it "
            "starts tracking automatically. If you do call this with pages, they "
            "will be logged rather than discarded."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "basis": {
                    "type": "string",
                    "enum": [
                        "asked_to_add",
                        "started_it",
                        "considering",
                        "someone_else",
                        "no_such_position",
                    ],
                    "description": (
                        "What they told you. 'considering': they are thinking about "
                        "reading it but haven't asked you to add it. 'someone_else': "
                        "only another person is reading it or wants to. "
                        "'no_such_position': they picked by position, but the list on "
                        "screen is shorter than that, such as the third of two."
                    ),
                },
                "book_title": {"type": "string"},
                "author": _AUTHOR,
                "google_books_id": _LISTED_ID,
                "pages": {
                    "type": "integer",
                    "description": "Pages already read, if the user mentioned a number.",
                },
            },
            "required": ["basis", "book_title", "author"],
        },
    },
}

UNDO_LAST_LOG_DEF = {
    "type": "function",
    "function": {
        "name": "undo_last_log",
        "description": (
            "Undo the last change to the user's reading, whichever book it was for: a "
            "new entry, pages taken off or a book removed. "
            "Use for 'undo that', 'undo my last log', 'I logged that by mistake', but "
            "not for an entry they name by its day or pages, as in 'scrap the thirty': "
            "that is log_reading with delete_entry. "
            "Takes no arguments — the backend knows which entry was last, so do "
            "not work out an amount and call log_reading with reduce instead. "
            "Always call it for an undo request, even if the conversation suggests "
            "nothing is left: entries can be logged in other chats or through the "
            "API, and only the backend knows."
        ),
        "parameters": {"type": "object", "properties": {}},
    },
}

READING_STATS_DEF = {
    "type": "function",
    "function": {
        "name": "reading_stats",
        "description": (
            "Count the pages read in a period, overall or for one book. With "
            "book_title it also says when they will finish at their recent pace or "
            "one they suggest, or what pace a deadline needs."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "period": {"type": "string", "enum": list(get_args(StatsPeriod))},
                "book_title": {
                    "type": "string",
                    "description": "Only for a question about one book.",
                },
                "pages_per_day": {
                    "type": "integer",
                    "description": "A daily pace they are asking about.",
                },
                "finish_by": {
                    "type": "string",
                    "description": "A day they want to finish by, as YYYY-MM-DD.",
                },
            },
        },
    },
}

RECOMMEND_BOOKS_DEF = {
    "type": "function",
    "function": {
        "name": "recommend_books",
        "description": (
            "Suggest what to read next: one book, or as many as they ask for, up to "
            "five at a time. Choose real, published books that fit what they asked for "
            "and what they have read, leaving out books they already track. Each is "
            "looked up first, and only one that exists is shown."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "how_many": {
                    "type": "integer",
                    "description": "The number they asked for. One if they gave none.",
                },
                "books": {
                    "type": "array",
                    "minItems": 1,
                    "items": {
                        "type": "object",
                        "properties": {
                            "title": {"type": "string"},
                            "author": {"type": "string"},
                            "pitch": {
                                "type": "string",
                                "description": (
                                    "What to tell them, the way a friend would: one "
                                    "or two short sentences that suggest the book by "
                                    "name, in *italics*, and say why it suits them."
                                ),
                            },
                            "next_messages": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": (
                                    "Three things they are likely to ask next about "
                                    "this pick, in their own voice and at most seven "
                                    "words each, such as 'Is it part of a series?'. "
                                    "Adding it and asking for a different one have "
                                    "buttons of their own."
                                ),
                            },
                        },
                        "required": ["title", "author", "pitch", "next_messages"],
                    },
                },
            },
            "required": ["how_many", "books"],
        },
    },
}

TOOL_DEFINITIONS = [
    LOG_READING_DEF,
    SEARCH_BOOKS_DEF,
    SHOW_PROGRESS_DEF,
    START_TRACKING_DEF,
    UNDO_LAST_LOG_DEF,
    READING_STATS_DEF,
    RECOMMEND_BOOKS_DEF,
]

TOOL_STATUS = {
    "log_reading": "Updating your reading…",
    "search_books": "Searching for books…",
    "show_progress": "Checking your books…",
    "start_tracking": "Adding it to your books…",
    "undo_last_log": "Undoing that…",
    "reading_stats": "Adding up your pages…",
    "recommend_books": "Picking a book…",
}

LOOKUPS = {"search_books", "show_progress", "recommend_books"}

_IN_WORDS = {"asked_a_question", "asked_how_long"}

_PLACES = ("percentage", "pages_left", "on_page")
_AMOUNTS = ("pages", *_PLACES)
_WAS = ("was_book_id", "was_pages", "was_date")
_DAYS_AGO = re.compile(r"(\d{1,3}) days? ago")
_MAX_STORED_DESCRIPTION = 1000
_MAX_RECOMMENDATIONS = 5


def _reply(elements: list[dict], suggestions: Chips, **more: bool | list[str]) -> dict:
    return {
        "elements": elements,
        "suggestions": suggestions,
        "failed": False,
        "suggests": False,
        "asks": False,
        "in_words": False,
        "next_messages": [],
        **more,
    }


def _compact_search_results(books: list[Book]) -> list[dict]:
    compact = []
    for book in books:
        data = book.model_dump(mode="json")
        description = data["description"] or ""
        if len(description) > _MAX_STORED_DESCRIPTION:
            data["description"] = description[:_MAX_STORED_DESCRIPTION].rstrip() + "…"
        compact.append(data)
    return compact


def _recent_results(context: dict) -> list[dict]:
    return context["metadata"].get("recent_search_results") or []


def _remember_results(context: dict, books: list[Book]) -> None:
    context["metadata"]["recent_search_results"] = _compact_search_results(books)


def _volume_id(args: dict, context: dict) -> str | None:
    volume_id = args.get("google_books_id")
    shown = {book["google_books_id"] for book in _recent_results(context)}
    return volume_id if context.get("clicked") or volume_id in shown else None


def last_log_after(call: dict, last_log: dict) -> dict:
    if call.get("again"):
        return last_log
    if call["name"] == "undo_last_log":
        return {"failed": True}
    return call if call["name"] in ("log_reading", "start_tracking") else last_log


def _is_new_entry(args: dict, logged: dict, said: str) -> bool:
    if args.get("date") != logged.get("date"):
        return True
    amounts = {args[key] for key in _AMOUNTS if args.get(key)}
    numbers = {int(number) for number in re.findall(r"\d+", said)}
    return bool(amounts & numbers) and not _same_book(args, logged)


def _same_book(args: dict, logged: dict) -> bool:
    return is_same_title(args.get("book_title") or "", logged.get("book_title") or "")


def _names_an_entry(args: dict) -> bool:
    return any(args.get(key) for key in _WAS)


def _says_where(args: dict) -> bool:
    return any(args.get(key) for key in _PLACES)


def _is_last(args: dict, context: dict) -> bool:
    logged = context["last_log"].get("args")
    day, was_day, was_pages = map(args.get, ("date", "was_date", "was_pages"))
    if not logged:
        return not _names_an_entry(args) and day in (None, _day("today"))
    if context.get("clicked"):
        return False
    if any(args.get(key) and args[key] == logged.get(key) for key in _PLACES):
        return True

    amounts = [logged.get(key) for key in (*_AMOUNTS, "was_pages")]
    days = [logged.get("date"), logged.get("was_date")]
    was_deleted = logged.get("action") == "delete_entry"
    if was_pages and was_pages not in amounts and not was_deleted:
        return False
    if was_day and days[0] and was_day not in days:
        return False

    amount_is_new = any(args.get(key) not in (None, logged.get(key)) for key in _AMOUNTS)
    changes = (
        not _same_book(args, logged),
        bool(days[0]) and day not in (None, days[0]),
        amount_is_new
        and not was_deleted
        and not (_says_where(args) and _says_where(logged)),
    )
    return bool(was_pages) or sum(changes) < 2


def _of_an_earlier_entry(args: dict) -> dict:
    if _says_where(args) and not args.get("pages"):
        return {**args, "action": "set"}
    pages_change = args.get("pages") not in (None, args.get("was_pages"))
    by_default = not args.get("was_date") and args.get("date") == _day("today")
    if by_default or (pages_change and not args.get("was_date")):
        return {**args, "date": None}
    return args


def _corrected(args: dict, context: dict) -> dict:
    if _names_an_entry(args) and not _is_last(args, context):
        return _of_an_earlier_entry(args)
    last_log = context["last_log"]
    logged = last_log.get("args", {})
    action = "replace"
    if last_log.get("failed"):
        action = logged.get("action") or "add"
    elif last_log.get("just_now") and not _same_book(args, logged):
        action = "add"
    elif args.get("basis") == "read_it" and _is_new_entry(
        args, logged, context["said"]
    ):
        action = "add"
    elif not any(args.get(key) for key in _AMOUNTS) and not _same_book(args, logged):
        args = {**args, **{key: logged[key] for key in _AMOUNTS if logged.get(key)}}
    if action == "add" and args.get("percentage") is not None:
        action = "set"
    by_default = not args.get("was_date") and args.get("date") == _day("today")
    pages_change = args.get("pages") not in (None, logged.get("pages"))
    if action == "replace" and by_default and pages_change:
        args = {**args, "date": None}
    return {**args, "action": action}


def _deleted(args: dict) -> dict:
    day = args.get("was_date") or args.get("date")
    if day == _day("today") and not args.get("was_date"):
        day = None
    was = {"date": day, "was_date": day, "pages": None}
    return {**args, "action": "delete_entry", **was}


def _day(said: str) -> str:
    counted = _DAYS_AGO.fullmatch(said)
    ago = int(counted[1]) if counted else {"today": 0, "yesterday": 1}.get(said)
    if ago is None:
        return said
    return f"{datetime.now(UTC) - timedelta(days=ago):%Y-%m-%d}"


def _is_a_year_off(day: date, said: str) -> bool:
    days_ago = (datetime.now(UTC).date() - day).days
    return 365 <= days_ago <= 372 and not re.search(r"\d{4}", said)


def with_days_ago(args: dict) -> dict:
    today = datetime.now(UTC)
    names = {f"{today - timedelta(days=ago):%Y-%m-%d}": f"{ago} days ago" for ago in range(2, 8)}
    names |= {_day("today"): "today", _day("yesterday"): "yesterday"}
    days = {key: args[key] for key in ("date", "was_date") if args.get(key)}
    return {**args, **{key: names.get(day, day) for key, day in days.items()}}


def as_meant(args: dict, context: dict) -> dict:
    days = {key: _day(args[key]) for key in ("date", "was_date") if args.get(key)}
    args = {**args, **days}
    action = args.get("action")
    if action not in ("replace", "delete_entry"):
        return args

    deletes = action == "delete_entry"
    if deletes and not args.get("was_pages"):
        args["was_pages"] = args.get("pages")
    [*so_far] = (b.pages_read for b in context["reading"] if is_same_title(b.title, args.get("book_title") or ""))
    if args.get("was_pages") in so_far and (deletes or args.get("was_date")):
        args["was_pages"] = None
    if deletes or (args.get("pages") == 0 and _names_an_entry(args)):
        return _deleted(args)
    return _corrected({**args, "pages": args.get("pages") or None}, context)


def _parse_date(date_str: str | None) -> date | None:
    if not date_str:
        return None
    try:
        return datetime.fromisoformat(date_str).date()
    except ValueError:
        raise BusinessLogicError(
            f"'{date_str}' isn't a date I can use. Write it as YYYY-MM-DD."
        ) from None


async def _resolve_book(args: dict, context: dict) -> Book:
    return await get_book_service(context["conn"]).resolve(
        args.get("book_title"),
        author=args.get("author"),
        volume_id=_volume_id(args, context),
        recent_results=_recent_results(context),
        reader_id=context["user"].id,
    )


def _wrong_entry(args: dict, context: dict) -> EntryRef | None:
    last_log = context["last_log"]
    if args["action"] == "replace" and _is_last(args, context):
        args = last_log.get("args", {}) if last_log.get("failed") else {}
    elif args["action"] == "replace" and not _names_an_entry(args):
        raise TryAgain(
            "Nothing has changed yet, because this can't be their last entry. If their "
            "place in this book was wrong, call it again with action set. Otherwise call "
            "it again with was_pages and was_date: what the wrong entry has now, going by "
            "this chat. Ask them only if you can't tell."
        )
    pages = args.get("was_pages")
    if not isinstance(pages, int | None):
        raise BusinessLogicError("The number of pages must be a whole number.")
    entry = EntryRef(
        book_id=args.get("was_book_id"),
        pages=pages or None,
        read_on=_parse_date(args.get("was_date")),
    )
    return entry if entry != EntryRef() else None


async def execute_log_reading(args: dict, context: dict) -> dict:
    suggest = context["suggest"]
    book = await _resolve_book(args, context)
    read_on = _parse_date(args.get("date"))
    if read_on and _is_a_year_off(read_on, context["said"]):
        raise TryAgain(
            f"Nothing was saved, because {read_on} is a year ago. Count the days from "
            "today instead, as in '2 days ago', or write the right year."
        )
    action = args.get("action") or "add"
    given = {key: args.get(key) for key in _AMOUNTS}
    if action == "delete_entry" and args.get("basis") != "correction":
        raise TryAgain("Nothing was deleted, because they didn't ask for that.")
    about_one = action in ("replace", "delete_entry")
    entry = _wrong_entry(args, context) if about_one else None
    try:
        result = await get_reading_service(context["conn"]).log_reading(
            context["user"].id,
            book.id,
            action=action,
            session_date=read_on,
            entry=entry,
            **given,
        )
    except UnclearEntryError as e:
        last_log = context["last_log"]
        was_asked = last_log.get("args", {}).get("action") in ("replace", "delete_entry")
        if action == "replace" and last_log.get("failed") and not (e.all_fit or was_asked):
            return await execute_log_reading({**args, "action": "add"}, context)
        ref = {"book_title": book.title, "google_books_id": book.google_books_id}
        chips = which_entry(e.entries, {**args, **ref})
        return _reply([ui.text(e.message, style="info")], chips, failed=True, asks=True)
    except BusinessLogicError as e:
        if action == "add" and not any(given.values()):
            chips = suggest.pages_to_log(book, args.get("date"))
            return _reply([ui.text(e.message)], chips, asks=True)
        return _problem(e.message, "warning", suggest.after_failed_log(book))

    back = result.restored
    aside = f" **'{back.title}'** is back on page {back.pages_read}." if back else ""
    if result.action == "remove":
        message = f"Removed **'{book.title}'** from your tracking list."
        style = "success"
        chips = AFTER_REMOVAL
        if not result.sessions_removed:
            message = f"**'{book.title}'** isn't on your list."
            style = "info"
            aside = aside or ' "Undo that" brings back a book you just removed.'
            chips = suggest.anytime()
        return _reply([ui.text(message + aside, style=style)], chips)

    earlier = read_on and read_on != datetime.now(UTC).date()
    day = f" for {read_on.day} {read_on:%B}" if earlier else ""
    amount = f"{result.pages} pages" if args.get("pages") else f"page {result.pages}"
    message = {
        "add": f"Logged **{result.pages} pages** of **'{book.title}'**{day}.",
        "reduce": f"Reduced progress by **{result.pages_reduced} pages** for **'{book.title}'**.",
        "set": f"Set progress to **page {result.pages}** for **'{book.title}'**.",
        "replace": f"Changed your last entry to **{amount}** of **'{book.title}'**{day}.",
        "delete_entry": f"Deleted **{result.corrected}**.",
    }[result.action]
    swapped = result.action == "replace" and not result.pages
    if swapped:
        message = f"Changed your last entry: **'{book.title}'** is on your list."
    if result.action == "replace" and (before := result.corrected):
        day = read_on or before.read_on
        after = LoggedEntry(book=book, pages=result.pages, read_on=day)
        message = f"Changed {before} to **{after}**."

    elements = [ui.text(message + aside, style="success")]
    chips = AFTER_REMOVAL
    if result.progress:
        elements.append(ui.book_progress_card(result.progress.model_dump(mode="json")))
        follow_up = suggest.after_log
        if not result.progress.pages_read:
            follow_up = suggest.after_tracking
        elif swapped:
            follow_up = suggest.after_progress
        chips = follow_up(result.progress)
    return _reply(elements, chips)


async def execute_search_books(args: dict, context: dict) -> dict:
    if args.get("basis") == "asked_about_a_book":
        raise TryAgain("There is nothing to look up. Answer from what you know.")

    query = args.get("query", "")
    books = await get_book_service(context["conn"]).search(
        query, search_by=args.get("search_by"), author=args.get("author")
    )
    if not books:
        return _reply(
            [
                ui.text(
                    f"No books found matching '{query}'. Try a different search term.",
                    style="info",
                )
            ],
            AFTER_EMPTY_SEARCH,
        )

    _remember_results(context, books)
    return _reply(
        [
            ui.text(f"Books matching **'{query}'**:"),
            ui.book_list([book.model_dump(mode="json") for book in books]),
        ],
        partial(context["suggest"].after_search, books),
    )


async def execute_show_progress(args: dict, context: dict) -> dict:
    user, suggest = context["user"], context["suggest"]
    reading_service = get_reading_service(context["conn"])

    if args.get("book_title"):
        book = await _resolve_book(args, context)
        progress = await reading_service.get_book_progress(user.id, book.id)
        if not progress:
            return _reply(
                [
                    ui.text(
                        f"You haven't started reading **'{book.title}'** yet.",
                        style="info",
                    )
                ],
                suggest.untracked(book),
            )
        return _reply(
            [
                ui.text(f"Your progress on **'{book.title}'**:"),
                ui.book_progress_card(progress.model_dump(mode="json")),
            ],
            suggest.after_progress(progress),
        )

    filter_by, limit = args.get("filter"), args.get("limit")
    all_progress = await reading_service.get_all_progress(
        user.id, filter_by=filter_by, sort_by=args.get("sort_by"), limit=limit
    )
    if not all_progress and filter_by:
        return _reply(
            [ui.text(f"No books are {filter_by.replace('_', ' ')}.", style="info")],
            suggest.anytime(),
        )
    if not all_progress:
        return _reply(
            [ui.text("You haven't tracked any reading yet!", style="info")],
            suggest.anytime(),
        )

    books = [progress.model_dump(mode="json") for progress in all_progress]
    return _reply(
        [
            ui.text("Your reading progress:"),
            ui.book_progress_card(books[0]) if limit == 1 else ui.book_list(books),
        ],
        suggest.after_books(all_progress),
    )


async def execute_start_tracking(args: dict, context: dict) -> dict:
    book = await _resolve_book(args, context)
    result = await get_reading_service(context["conn"]).start_tracking(
        context["user"].id, book.id, pages=args.get("pages") or 0
    )

    suggest = context["suggest"]
    progress = result.progress.model_dump(mode="json")
    if not result.created and not result.pages_logged:
        return _reply(
            [
                ui.text(f"You're already tracking **'{book.title}'**!"),
                ui.book_progress_card(progress),
            ],
            suggest.after_progress(result.progress),
        )

    if result.created and result.pages_logged:
        opening = (
            f"Added **'{book.title}'** to your reading list and logged "
            f"**{result.pages_logged} pages**."
        )
    elif result.created:
        opening = (
            f"Great! I've added **'{book.title}'** to your reading list. "
            "Start logging your pages whenever you're ready!"
        )
    else:
        opening = f"Logged **{result.pages_logged} pages** of **'{book.title}'**."

    follow_up = suggest.after_log if result.pages_logged else suggest.after_tracking
    return _reply(
        [ui.text(opening, style="success"), ui.book_progress_card(progress)],
        follow_up(result.progress),
    )


async def execute_undo_last_log(args: dict, context: dict) -> dict:
    result = await get_reading_service(context["conn"]).undo_last_log(
        context["user"].id
    )
    title = result.book.title
    if result.session is None or result.action in ("replace", "delete_entry"):
        message = f"Undone: **'{title}'** is back to where it was."
    elif pages := result.session.pages_read:
        message = f"Undid your last entry: **{pages} pages** of **'{title}'**."
        if result.progress is None:
            message += (
                f" That was its only entry, so **'{title}'** is no longer tracked."
            )
    else:
        message = f"Undid tracking **'{title}'**."

    elements = [ui.text(message, style="success")]
    if result.progress:
        elements.append(ui.book_progress_card(result.progress.model_dump(mode="json")))
    return _reply(elements, context["suggest"].after_undo(result.progress))


def _describe_forecast(forecast: Forecast, args: dict) -> str:
    finish = forecast.finish_on
    day = f"**{finish.day} {finish:%B %Y}**"
    if args.get("finish_by"):
        return (
            f"Finishing the last {forecast.pages_left} by {day} takes about "
            f"{forecast.pages_per_day} pages a day."
        )

    pace = f"{forecast.pages_per_day} pages a day"
    if not args.get("pages_per_day"):
        pace = f"your recent pace of about {pace}"
    if finish <= datetime.now(UTC).date():
        return (
            f"At {pace}, the last {forecast.pages_left} fit into one day, so it could be "
            "finished **today**."
        )
    days = "1 day" if forecast.days == 1 else f"{forecast.days} days"
    return (
        f"At {pace}, the last {forecast.pages_left} would take about {days}, "
        f"until around {day}."
    )


def _describe_stats(stats: ReadingStats, args: dict) -> str:
    period = "so far" if stats.period == "all_time" else stats.period.replace("_", " ")
    if stats.pages:
        days = "1 day" if stats.days_read == 1 else f"{stats.days_read} days"
        books = ", ".join(f"{book.title} {book.pages}" for book in stats.books)
        sentences = [
            f"**{stats.pages} pages** {period}, read on {days}: {books}.",
            f"That averages {stats.pages_per_day} a day.",
        ]
    else:
        sentences = [f"No pages logged {period}."]

    if stats.forecast:
        sentences.append(_describe_forecast(stats.forecast, args))
    elif stats.progress and stats.progress.pages_read < stats.progress.total_pages:
        sentences.append("It hasn't been read lately, so there's no pace to go on.")
    return " ".join(sentences)


async def execute_reading_stats(args: dict, context: dict) -> dict:
    book = await _resolve_book(args, context) if args.get("book_title") else None
    finish_by = _parse_date(args.get("finish_by"))
    stats = await get_reading_service(context["conn"]).get_stats(
        context["user"].id,
        period=args.get("period") or "this_week",
        book_id=book.id if book else None,
        pages_per_day=args.get("pages_per_day"),
        finish_by=finish_by,
    )
    return _reply(
        [ui.text(_describe_stats(stats, args))],
        context["suggest"].after_stats(stats),
    )


def _listed(args: dict, key: str, kind: type) -> list:
    given = args.get(key)
    return [x for x in given if isinstance(x, kind)] if isinstance(given, list) else []


async def _look_up(service: BookService, pick: dict) -> Book | None:
    try:
        return await service.find(pick.get("title") or "", pick.get("author") or "")
    except ExternalServiceError:
        logger.warning("Couldn't check a recommendation", exc_info=True)
        return None


async def execute_recommend_books(args: dict, context: dict) -> dict:
    how_many = max(1, args.get("how_many") or 1)
    picks = _listed(args, "books", dict)[:_MAX_RECOMMENDATIONS]
    if not picks:
        raise TryAgain(
            "You named no books, so none are shown. Call it again with them."
        )
    service = get_book_service(context["conn"])
    found = await asyncio.gather(*(_look_up(service, pick) for pick in picks))

    tracked = [book.title for book in context["reading"]]
    matches = [
        (
            book,
            (pick.get("pitch") or "").strip() or f"How about *{book.title}*?",
            _listed(pick, "next_messages", str),
        )
        for book, pick in zip(found, picks, strict=True)
        if book and not any(is_same_title(book.title, title) for title in tracked)
    ][:how_many]
    if not matches:
        reason = "They already track that." if any(found) else "That wasn't found."
        raise TryAgain(f"{reason} Suggest a different book.")

    books = [book for book, *_ in matches]
    _remember_results(context, books)
    suggest = context["suggest"]
    if how_many == 1:
        [(book, pitch, next_messages)] = matches
        card = {**book.model_dump(mode="json"), "description": None}
        return _reply(
            [ui.text(pitch), ui.book_list([card])],
            suggest.after_recommending(book),
            suggests=True,
            next_messages=next_messages,
        )

    cards = [
        {**book.model_dump(mode="json"), "description": pitch.replace("*", "")}
        for book, pitch, _ in matches
    ]
    return _reply(
        [ui.text("Here's what I'd read next:"), ui.book_list(cards)],
        partial(suggest.after_listing, books),
    )


_TOOL_DISPATCH = {
    "log_reading": execute_log_reading,
    "search_books": execute_search_books,
    "show_progress": execute_show_progress,
    "start_tracking": execute_start_tracking,
    "undo_last_log": execute_undo_last_log,
    "reading_stats": execute_reading_stats,
    "recommend_books": execute_recommend_books,
}


async def execute_tool(tool_name: str, args: dict, context: dict) -> dict:
    basis, suggest = args.get("basis"), context["suggest"]
    if basis in _NOT_SAVED:
        ref = {
            "book_title": args.get("book_title"),
            "author": args.get("author"),
            "google_books_id": _volume_id(args, context),
        }
        chips = suggest.not_saved(basis, ref, _recent_results(context))
        text = ui.text(_NOT_SAVED[basis], style="info")
        return _reply([text], chips, failed=True, asks=bool(chips))
    if tool_name not in _TOOL_DISPATCH:
        logger.warning("Unknown tool requested: %s", tool_name)
        return _problem(f"Unknown tool: {tool_name}", "error", suggest.anytime())

    try:
        result = await _TOOL_DISPATCH[tool_name](args, context)
    except ExternalServiceError as e:
        return _problem(f"Search failed: {e.message}", "error", AFTER_ERROR)
    except BookResolutionError as e:
        return _problem(e.message, "warning", suggest.not_found(args.get("book_title")))
    except DomainException as e:
        return _problem(e.message, "warning", suggest.anytime())
    result["in_words"] = basis in _IN_WORDS
    return result


def _problem(message: str, style: str, suggestions: Chips) -> dict:
    return _reply([ui.text(message, style=style)], suggestions, failed=True)

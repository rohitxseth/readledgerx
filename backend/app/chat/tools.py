import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import get_args

from app.chat import ui
from app.core.dependencies import get_book_service, get_reading_service
from app.core.exceptions import (
    BookResolutionError,
    BusinessLogicError,
    DomainException,
    ExternalServiceError,
)
from app.schemas.models import (
    Book,
    Forecast,
    LogAction,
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
                        "'correction': they want what was saved changed or removed. "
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
                "google_books_id": _LISTED_ID,
                "action": {
                    "type": "string",
                    "enum": list(get_args(LogAction)),
                    "description": (
                        "'add' for pages just read (the default). 'set' for where "
                        "they are now, or to correct it: on_page, a percentage, or "
                        "100 percent when they finished it. 'replace' when what they "
                        "just logged had the wrong number of pages or the wrong book, "
                        "even a finished one: repeat that entry with the right ones, "
                        "and the same number if only the book was wrong. "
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
                        "The day they read it, as YYYY-MM-DD. Last night is yesterday."
                    ),
                },
            },
            "required": ["basis", "book_title", "date"],
        },
    },
}

SEARCH_BOOKS_DEF = {
    "type": "function",
    "function": {
        "name": "search_books",
        "description": (
            "Search for an author, title, genre or topic the user named, and list what "
            "is found. When they want ideas for what to read, or a good book about "
            "something, use recommend_books instead. When they ask about a book, answer "
            "from what you know."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "basis": {
                    "type": "string",
                    "enum": ["asked_to_find", "asked_about_a_book"],
                    "description": (
                        "What they told you. 'asked_to_find': they want to find or see "
                        "books. 'asked_about_a_book': they want to know something about "
                        "a book, such as what it is about or if it is any good."
                    ),
                },
                "query": {"type": "string"},
                "search_by": {"type": "string", "enum": ["title", "author"]},
            },
            "required": ["basis", "query"],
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
                        "no_such_position",
                    ],
                    "description": (
                        "What they told you. 'considering': they are thinking about "
                        "reading it but haven't asked you to add it. "
                        "'no_such_position': they picked by position, but the list on "
                        "screen is shorter than that, such as the third of two."
                    ),
                },
                "book_title": {"type": "string"},
                "google_books_id": _LISTED_ID,
                "pages": {
                    "type": "integer",
                    "description": "Pages already read, if the user mentioned a number.",
                },
            },
            "required": ["basis", "book_title"],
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
            "Use for 'undo that', 'undo my last log', 'I logged that by mistake'. "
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
            "three. Choose real, published books that fit what they asked for and what "
            "they have read, leaving out books they already track. Each is looked up "
            "first, and only one that exists is shown."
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
                        },
                        "required": ["title", "author", "pitch"],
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

_MAX_RECENT_RESULTS = 10
_MAX_STORED_DESCRIPTION = 1000
_MAX_RECOMMENDATIONS = 3

_RANKED_HEADERS = {
    ("pages_read", True): "Your most read book:",
    ("pages_read", False): "Your books, most read first:",
    ("percent_complete", True): "The book you're closest to finishing:",
    ("percent_complete", False): "Your books, closest to finishing first:",
    ("last_read", True): "What you read most recently:",
    ("last_read", False): "Your books, most recently read first:",
}

_FILTER_HEADERS = {
    "completed": "Books you've **completed**:",
    "in_progress": "Books you're **currently reading**:",
    "not_started": "Books you've tracked but **not started**:",
}

_FILTER_LABELS = {
    "completed": "completed",
    "in_progress": "currently reading",
    "not_started": "not started",
}


def _reply(
    elements: list[dict],
    suggestions: list[str | dict],
    metadata_updates: dict | None = None,
    suggests: bool = False,
) -> dict:
    return {
        "elements": elements,
        "suggestions": suggestions,
        "metadata_updates": metadata_updates or {},
        "suggests": suggests,
        "in_words": False,
    }


def _compact_search_results(books: list[Book]) -> list[dict]:
    compact = []
    for book in books[:_MAX_RECENT_RESULTS]:
        data = book.model_dump(mode="json")
        description = data.get("description")
        if description and len(description) > _MAX_STORED_DESCRIPTION:
            data["description"] = description[:_MAX_STORED_DESCRIPTION].rstrip() + "…"
        compact.append(data)
    return compact


def _recent_results(context: dict | None) -> list[dict]:
    metadata = (context or {}).get("metadata") or {}
    if not isinstance(metadata, dict):
        return []
    results = metadata.get("recent_search_results")
    return results if isinstance(results, list) else []


def _preferred_volume_id(args: dict | None) -> str | None:
    action_data = (args or {}).get("action_data") or {}
    payload = action_data.get("payload") or {}
    return payload.get("google_books_id")


def _listed_volume_id(args: dict, context: dict) -> str | None:
    shown = {book.get("google_books_id") for book in _recent_results(context)}
    volume_id = args.get("google_books_id")
    return volume_id if volume_id in shown else None


def _book_ref(book: Book) -> dict:
    ref = {"book_title": book.title}
    if book.google_books_id:
        ref["google_books_id"] = book.google_books_id
    return ref


def _parse_date(date_str: str | None) -> datetime | None:
    if not date_str:
        return None
    normalized = date_str.lower().strip()
    if normalized == "today":
        return datetime.now(UTC)
    if normalized == "yesterday":
        return datetime.now(UTC) - timedelta(days=1)
    try:
        return datetime.fromisoformat(date_str)
    except ValueError:
        raise BusinessLogicError(
            f"'{date_str}' isn't a date I can use. Write it as YYYY-MM-DD."
        ) from None


async def _resolve_book(
    title: str, context: dict, args: dict
) -> tuple[Book | None, dict | None]:
    volume_id = _preferred_volume_id(args) or _listed_volume_id(args, context)
    if not title and not volume_id:
        return None, _reply(
            [
                ui.text(
                    "Which book? Try: **I read 50 pages of Harry Potter**",
                    style="warning",
                )
            ],
            ["Show my progress", "Help"],
        )

    try:
        book = await get_book_service(context["conn"]).resolve(
            title,
            volume_id=volume_id,
            recent_results=_recent_results(context),
            reader_id=context["user"].id,
        )
    except ExternalServiceError as e:
        return None, _reply(
            [ui.text(f"Search failed: {e.message}", style="error")],
            ["Try again", "Help"],
        )
    except BookResolutionError:
        return None, _reply(
            [
                ui.text(
                    f"I couldn't find a book matching **'{title}'**.", style="warning"
                )
            ],
            ["Search books", "Help"],
        )
    return book, None


def _refusal(args: dict) -> dict | None:
    reason = _NOT_SAVED.get(args.get("basis"))
    return reason and _reply(
        [ui.text(reason, style="info")], ["Show my progress", "Help"]
    )


def _log_action(args: dict, context: dict) -> str:
    action = args.get("action") or "add"
    last_log = context.get("last_log") or {}
    another_day = args.get("date") != last_log.get("date")
    if action == "replace" and args.get("basis") == "read_it" and another_day:
        return "add" if args.get("percentage") is None else "set"
    return action


async def execute_log_reading(args: dict, context: dict) -> dict:
    if refusal := _refusal(args):
        return refusal

    book, error = await _resolve_book(args.get("book_title", ""), context, args)
    if error:
        return error

    try:
        read_on = _parse_date(args.get("date"))
        result = await get_reading_service(context["conn"]).log_reading(
            context["user"].id,
            book.id,
            action=_log_action(args, context),
            pages=args.get("pages"),
            percentage=args.get("percentage"),
            pages_left=args.get("pages_left"),
            on_page=args.get("on_page"),
            session_date=read_on,
        )
    except DomainException as e:
        return _reply(
            [ui.text(e.message, style="warning")], ["Show my progress", "Help"]
        )

    back = result.restored
    aside = f" **'{back.title}'** is back on page {back.pages_read}." if back else ""
    if result.action == "remove":
        message = f"I've removed **'{book.title}'** from your tracking list."
        style = "success"
        if not result.sessions_removed:
            message = f"**'{book.title}'** isn't on your list."
            style = "info"
            aside = aside or ' "Undo that" brings back a book you just removed.'
        return _reply(
            [ui.text(message + aside, style=style)],
            ["Show my progress", "Search books"],
        )

    earlier = read_on and read_on.date() != datetime.now(UTC).date()
    day = f" for {read_on.day} {read_on:%B}" if earlier else ""
    amount = f"{result.pages} pages" if args.get("pages") else f"page {result.pages}"
    message = {
        "add": f"Logged **{result.pages} pages** of **'{book.title}'**{day}.",
        "reduce": f"Reduced progress by **{result.pages_reduced} pages** for **'{book.title}'**.",
        "set": f"Set progress to **page {result.pages}** for **'{book.title}'**.",
        "replace": f"Changed your last entry to **{amount}** of **'{book.title}'**{day}.",
    }[result.action]

    elements = [ui.text(message + aside, style="success")]
    if result.progress:
        elements.append(ui.book_progress_card(result.progress.model_dump(mode="json")))
    return _reply(elements, ["Log more pages", "Show my progress", "Search books"])


async def execute_search_books(args: dict, context: dict) -> dict:
    if args.get("basis") == "asked_about_a_book":
        raise TryAgain("There is nothing to look up. Answer from what you know.")

    query = args.get("query", "")
    search_by = args.get("search_by")

    try:
        books = await get_book_service(context["conn"]).search(
            query, search_by=search_by
        )
    except ExternalServiceError as e:
        return _reply(
            [ui.text(f"Search failed: {e.message}", style="error")],
            ["Try again", "Help"],
        )
    except DomainException as e:
        return _reply([ui.text(e.message, style="warning")], ["Help"])

    if not books:
        return _reply(
            [
                ui.text(
                    f"No books found matching '{query}'. Try a different search term.",
                    style="info",
                )
            ],
            ["Search for another book", "Help"],
        )

    header = (
        f"Books by **{query}**:"
        if search_by == "author"
        else f"Books matching **'{query}'**:"
    )
    return _reply(
        [
            ui.text(header),
            ui.book_list([book.model_dump(mode="json") for book in books]),
        ],
        ["Track the first one", "Search for another book", "Show my progress"],
        {"recent_search_results": _compact_search_results(books)},
    )


async def execute_show_progress(args: dict, context: dict) -> dict:
    book_title = args.get("book_title")
    filter_by = args.get("filter")
    sort_by = args.get("sort_by")
    limit = args.get("limit")
    user = context["user"]
    reading_service = get_reading_service(context["conn"])

    if book_title:
        book, error = await _resolve_book(book_title, context, args)
        if error:
            return error

        progress = await reading_service.get_book_progress(user.id, book.id)
        if not progress:
            return _reply(
                [
                    ui.text(
                        f"You haven't started reading **'{book_title}'** yet.",
                        style="info",
                    )
                ],
                [
                    ui.button("Start tracking it", "start_tracking", _book_ref(book)),
                    "Show my progress",
                ],
            )

        return _reply(
            ui.single_book_progress(
                f"Your progress on **'{book.title}'**:",
                progress.model_dump(mode="json"),
            ),
            ["Log pages", "Show all my books", "Search books"],
        )

    all_progress = await reading_service.get_all_progress(
        user.id, filter_by=filter_by, sort_by=sort_by, limit=limit
    )

    if not all_progress and filter_by:
        return _reply(
            [
                ui.text(
                    f"No books matching filter: **{_FILTER_LABELS.get(filter_by, filter_by)}**.",
                    style="info",
                )
            ],
            ["Show all my books", "Search books"],
        )

    if not all_progress:
        return _reply(
            [ui.text("You haven't tracked any reading yet!", style="info")],
            ["Search books", "What should I read next?", "Help"],
        )

    single = len(all_progress) == 1 and limit == 1
    header = _RANKED_HEADERS.get((sort_by, single)) or _FILTER_HEADERS.get(
        filter_by, "Your reading progress:"
    )

    if single:
        elements = ui.single_book_progress(
            header, all_progress[0].model_dump(mode="json")
        )
    else:
        elements = [
            ui.text(header),
            ui.book_list([p.model_dump(mode="json") for p in all_progress]),
        ]
    return _reply(elements, ["Log pages", "What should I read next?", "Search books"])


async def execute_start_tracking(args: dict, context: dict) -> dict:
    if refusal := _refusal(args):
        return refusal

    book, error = await _resolve_book(args.get("book_title", ""), context, args)
    if error:
        return error

    try:
        result = await get_reading_service(context["conn"]).start_tracking(
            context["user"].id, book.id, pages=args.get("pages") or 0
        )
    except DomainException as e:
        return _reply(
            [ui.text(e.message, style="warning")], ["Show my progress", "Help"]
        )

    progress = result.progress.model_dump(mode="json")
    if not result.created and not result.pages_logged:
        return _reply(
            ui.single_book_progress(
                f"You're already tracking **'{book.title}'**!", progress
            ),
            ["Log pages", "Show all my books", "Search books"],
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

    return _reply(
        [ui.text(opening, style="success"), ui.book_progress_card(progress)],
        ["Log pages", "Show my progress", "Search books"],
    )


async def execute_undo_last_log(args: dict, context: dict) -> dict:
    try:
        result = await get_reading_service(context["conn"]).undo_last_log(
            context["user"].id
        )
    except DomainException as e:
        return _reply([ui.text(e.message, style="info")], ["Show my progress", "Help"])

    title = result.book.title if result.book else "that book"
    if result.session is None:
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
    return _reply(elements, ["Show my progress", "Log pages", "Search books"])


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
    days = (finish - datetime.now(UTC).date()).days
    return (
        f"At {pace}, the last {forecast.pages_left} would take about "
        f"{'1 day' if days == 1 else f'{days} days'}, until around {day}."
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
    book = None
    if args.get("book_title"):
        book, error = await _resolve_book(args["book_title"], context, args)
        if error:
            return error

    try:
        finish_by = _parse_date(args.get("finish_by"))
        stats = await get_reading_service(context["conn"]).get_stats(
            context["user"].id,
            period=args.get("period") or "this_week",
            book_id=book.id if book else None,
            pages_per_day=args.get("pages_per_day"),
            finish_by=finish_by.date() if finish_by else None,
        )
    except DomainException as e:
        return _reply(
            [ui.text(e.message, style="warning")], ["Show my progress", "Help"]
        )

    return _reply(
        [ui.text(_describe_stats(stats, args))],
        ["How about last week?", "Show my progress", "What should I read next?"],
    )


async def _look_up(service: BookService, pick: dict) -> Book | None:
    try:
        return await service.find(pick.get("title") or "", pick.get("author") or "")
    except ExternalServiceError:
        logger.warning("Couldn't check a recommendation", exc_info=True)
        return None


async def execute_recommend_books(args: dict, context: dict) -> dict:
    how_many = max(1, args.get("how_many") or 1)
    picks = (args.get("books") or [])[:_MAX_RECOMMENDATIONS]
    service = get_book_service(context["conn"])
    found = await asyncio.gather(*(_look_up(service, pick) for pick in picks))

    tracked = {book.title.casefold() for book in context.get("reading") or []}
    matches = [
        (book, (pick.get("pitch") or "").strip() or f"How about *{book.title}*?")
        for book, pick in zip(found, picks, strict=True)
        if book and book.title.casefold() not in tracked
    ][:how_many]
    if not matches:
        reason = "They already track that." if any(found) else "That wasn't found."
        raise TryAgain(f"{reason} Suggest a different book.")

    books = [book for book, _ in matches]
    remembered = {"recent_search_results": _compact_search_results(books)}
    if how_many == 1:
        [(book, pitch)] = matches
        card = {**book.model_dump(mode="json"), "description": None}
        return _reply(
            [ui.text(pitch), ui.book_list([card])],
            [
                ui.button("Add to my books", "start_tracking", _book_ref(book)),
                "Something shorter",
                "Something different",
            ],
            remembered,
            suggests=True,
        )

    cards = [
        {**book.model_dump(mode="json"), "description": pitch.replace("*", "")}
        for book, pitch in matches
    ]
    return _reply(
        [ui.text("Here's what I'd read next:"), ui.book_list(cards)],
        ["Track the first one", "Something shorter", "Something different"],
        remembered,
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
    handler = _TOOL_DISPATCH.get(tool_name)
    if not handler:
        logger.warning("Unknown tool requested: %s", tool_name)
        return _reply([ui.text(f"Unknown tool: {tool_name}", style="error")], ["Help"])
    result = await handler(args, context)
    result["in_words"] = args.get("basis") == "asked_a_question"
    return result

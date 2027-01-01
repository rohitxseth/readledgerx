from datetime import UTC, datetime, timedelta
from uuid import NAMESPACE_URL, uuid5

import httpx
import pytest

from app.chat import tools
from app.chat.suggestions import AFTER_ERROR, Suggestions, blend
from app.core.dependencies import get_current_user, get_reading_service
from app.core.exceptions import ExternalServiceError
from app.main import app
from app.schemas.models import BookProgress, Forecast, ReadingStats
from app.services.book_service import BookService
from app.services.reading_service import ReadingService
from tests.conftest import (
    FakeBookRepository,
    FakeReadingRepository,
    FakeSearchClient,
    make_book,
    make_user,
)

USER = make_user()


def _book(title, read, total=400, days_ago=1, authors=("Frank Herbert",)) -> BookProgress:
    return BookProgress(
        book_id=uuid5(NAMESPACE_URL, title),
        title=title,
        authors=list(authors),
        total_pages=total,
        pages_read=read,
        progress_percentage=read / total * 100,
        last_read_date=datetime.now(UTC) - timedelta(days=days_ago),
        google_books_id=f"vol_{title}",
    )


DUNE = _book("Dune", 60)
DUNE_TODAY = _book("Dune", 60, days_ago=0)
HOBBIT = _book("The Hobbit, Or, There and Back Again", 200, 292, 2, ["J.R.R. Tolkien"])
HABITS = _book("Atomic Habits: Tiny Changes", 0, 320, 0, ["James Clear"])
EMMA = _book("Emma", 400, 400, 20, ["Jane Austen"])


def _suggest(*reading, **usual) -> Suggestions:
    pages = {DUNE.book_id: usual.get("dune"), HOBBIT.book_id: usual.get("hobbit")}
    return Suggestions(list(reading), {book: n for book, n in pages.items() if n})


def _labels(chips) -> list[str]:
    return [chip if isinstance(chip, str) else chip["label"] for chip in chips]


def _stats(period="this_week", progress=None, forecast=None) -> ReadingStats:
    return ReadingStats(
        period=period, pages=0, days_read=0, pages_per_day=0, books=[],
        progress=progress, forecast=forecast,
    )


def test_it_opens_with_the_book_they_read_last():
    assert _labels(_suggest(DUNE, HOBBIT).opening()) == [
        "I read 20 pages of Dune",
        "Log pages",
        "When will I finish Dune?",
        "How many pages this week?",
        "What should I read next?",
        "Show my progress",
    ]


def test_log_pages_is_for_choosing_between_books():
    assert "Log pages" not in _suggest(DUNE, EMMA).opening()


def test_a_tap_logs_their_usual_pages_of_that_exact_book():
    [log, *_] = _suggest(DUNE, dune=35).opening()
    assert log == {
        "label": "I read 35 pages of Dune",
        "action": "log_reading",
        "payload": {
            "basis": "read_it",
            "book_title": "Dune",
            "google_books_id": "vol_Dune",
            "date": "today",
            "pages": 35,
        },
    }


def test_the_last_few_pages_finish_the_book():
    nearly = _book("Dune", 385)
    [log, *_] = _suggest(nearly).opening()
    assert log["label"] == "I finished Dune"
    assert log["payload"]["percentage"] == 100


@pytest.mark.parametrize(
    "reading, first",
    [
        ([], "I'm reading Atomic Habits"),
        ([EMMA], "What should I read next?"),
        ([HABITS, DUNE], "I read 20 pages of Dune"),
        ([HABITS], "I read 20 pages of Atomic Habits"),
    ],
)
def test_it_opens_differently_for_every_reader(reading, first):
    assert _labels(_suggest(*reading).opening())[0] == first


def test_a_book_logged_today_is_not_offered_again():
    suggest = _suggest(DUNE_TODAY, HOBBIT)
    for chips in (suggest.anytime(), suggest.about(DUNE_TODAY)):
        assert not [label for label in _labels(chips) if label.startswith("I read")]


def test_only_a_book_they_are_still_reading_has_a_finish_date():
    for book in (HABITS, EMMA, _book("Dune", 60, days_ago=14)):
        labels = _labels(_suggest(book).about(book))
        assert not [label for label in labels if label.startswith("When will I finish")]


def test_every_book_they_are_reading_can_be_picked():
    suggest = _suggest(DUNE_TODAY, HOBBIT, HABITS, EMMA)
    picks = suggest.books_to_log()
    assert _labels(picks) == ["Dune", "The Hobbit", "Atomic Habits"]
    assert not [pick for pick in picks if "pages" in pick["payload"]]
    assert _labels(suggest.books_to_log(another=True)) == ["The Hobbit", "Atomic Habits"]
    assert _suggest(EMMA).books_to_log() == []


@pytest.mark.parametrize(
    "book, usual, labels",
    [
        (DUNE, None, ["10 pages", "20 pages", "30 pages", "40 pages", "I finished it"]),
        (DUNE, 5, ["5 pages", "10 pages", "15 pages", "20 pages", "I finished it"]),
        (_book("Dune", 385), None, ["5 pages", "10 pages", "I finished it"]),
        (_book("Dune", 396), None, ["I finished it"]),
    ],
)
def test_asking_how_many_pages_offers_amounts_that_fit(book, usual, labels):
    asked_about = make_book(id=book.book_id, title="Dune")
    chips = _suggest(book, dune=usual).pages_to_log(asked_about, "2026-12-30")
    assert _labels(chips) == labels
    assert {chip["payload"]["date"] for chip in chips} == {"2026-12-30"}


def test_amounts_fit_a_book_they_do_not_track_yet():
    chips = _suggest().pages_to_log(make_book(title="Emma", page_count=25), None)
    assert _labels(chips) == ["5 pages", "10 pages", "20 pages", "I finished it"]


@pytest.mark.parametrize(
    "reading, book, labels",
    [
        ([DUNE], DUNE_TODAY, ["When will I finish Dune?", "Undo that", "How many pages this week?"]),
        (
            [DUNE, HOBBIT],
            DUNE_TODAY,
            ["When will I finish Dune?", "Undo that", "Log another book", "How many pages this week?"],
        ),
        ([EMMA], EMMA, ["What should I read next?", "Undo that", "Another good book by Jane Austen"]),
    ],
)
def test_after_logging_they_can_look_ahead_or_take_it_back(reading, book, labels):
    assert _labels(_suggest(*reading).after_log(book)) == labels


def test_periods_lead_on_to_one_another():
    period, seen = "today", []
    while period not in seen:
        seen.append(period)
        [next_period, *_] = _suggest(DUNE).after_stats(_stats(period))
        period = next_period["payload"]["period"]
    assert seen == [
        "today", "this_week", "last_week", "this_month", "last_month", "this_year", "all_time",
    ]


def _forecast(pages_left, pages_per_day) -> Forecast:
    today = datetime.now(UTC).date()
    return Forecast(pages_left=pages_left, pages_per_day=pages_per_day, days=9, finish_on=today)


def test_a_finish_date_leads_to_what_if_i_read_faster():
    forecast = _forecast(340, 22)
    suggest = _suggest(DUNE)
    [faster, *rest] = suggest.after_stats(_stats(progress=DUNE, forecast=forecast))
    assert faster["label"] == "What if I read 30 pages a day?"
    assert faster["payload"]["pages_per_day"] == 30
    others = ["How many pages this week?", "Show my progress", "What should I read next?"]
    assert _labels(rest) == others

    almost_done = _stats(progress=DUNE, forecast=_forecast(30, 22))
    assert _labels(suggest.after_stats(almost_done)) == others


@pytest.mark.parametrize("total, labels", [
    (320, ["I read 20 pages of The Monster", "How long at 20 pages a day?"]),
    (18, ["I finished The Monster"]),
])
def test_a_book_they_have_not_started_can_still_be_planned(total, labels):
    monster = _book("The Monster", 0, total, 0)
    suggest = _suggest(monster)
    for chips in (suggest.after_tracking(monster), suggest.after_stats(_stats(progress=monster))):
        assert _labels(chips)[:len(labels)] == labels
        assert ("How long at 20 pages a day?" in _labels(chips)) is (total > 20)


def test_search_ideas_come_from_what_they_read():
    by_author, similar, *topics = _suggest(DUNE, HOBBIT, HABITS).search_ideas()
    assert by_author == "Another good book by Frank Herbert"
    assert similar == "Something like The Hobbit"
    assert len(set(topics)) == 2
    assert len(_suggest().search_ideas()) == 4


@pytest.mark.parametrize(
    "titles, reply, labels",
    [
        (
            ["Sapiens", "Homo Deus"],
            "*Sapiens* by Yuval Noah Harari is on the list.",
            ["Track Sapiens", "What's it about?", "Another good book by Ann Leckie"],
        ),
        (
            ["Stoicism", "Meditations", "How to Be a Stoic"],
            "There's *Meditations*, or the newer *How to Be a Stoic*.",
            ["Which one should I start with?", "Track Meditations", "Search for another book"],
        ),
        (
            ["Stoicism", "Meditations"],
            "Plenty to choose from.",
            ["Which one should I start with?", "Track Stoicism", "Search for another book"],
        ),
        (
            ["Dune", "Dune Messiah", "Children of Dune"],
            "*Dune* is the first one, and *Dune Messiah* follows it. *Dune Messiah* is shorter.",
            ["Track Dune Messiah", "What's it about?", "Another good book by Ann Leckie"],
        ),
        (
            ["Dune", "Dune: The Graphic Novel"],
            "You're already reading *Dune*.",
            ["When will I finish Dune?", "Show all my books", "What should I read next?", "How many pages this week?"],
        ),
    ],
)
def test_search_results_lead_to_what_the_reply_points_at(titles, reply, labels):
    books = [make_book(title=title, authors=["Ann Leckie"]) for title in titles]
    assert _labels(_suggest(DUNE).after_search(books, reply)) == labels


def test_an_author_in_the_reply_settles_which_of_two_books_it_is():
    tanner, sellars = (
        make_book(title="Stoicism", authors=[name]) for name in ("George Tanner", "JOHN SELLARS")
    )
    reply = "John Sellars's *Stoicism* is a clear introduction."
    suggest = _suggest(DUNE)

    track, _, another = suggest.after_search([tanner, sellars], reply)
    assert track["payload"]["google_books_id"] == sellars.google_books_id
    assert another == "Another good book by John Sellars"

    found = [book.model_dump(mode="json") for book in (tanner, sellars)]
    track, *_ = suggest.after_talking(reply, [], found)
    assert track["payload"]["google_books_id"] == sellars.google_books_id


@pytest.mark.parametrize(
    "reply, tracked, detail",
    [
        ("Start with *Meditations*.", "Track Meditations", "What's it about?"),
        ("*Meditations* or *Stoicism*?", "Track Meditations", "Which one should I start with?"),
        (
            "There's *Stoicism* and *Meditations*. *Meditations* is shorter.",
            "Track Meditations",
            "Which one should I start with?",
        ),
        ("All **3 books** are good. *Walden* too.", "Track Stoicism", "Which one should I start with?"),
        ("", "Track Stoicism", "Which one should I start with?"),
    ],
)
def test_a_list_of_suggestions_leads_to_the_one_the_reply_picks(reply, tracked, detail):
    books = [make_book(title=title) for title in ("Stoicism", "Meditations")]
    chips = _suggest(DUNE).after_listing(books, reply)
    assert _labels(chips) == [tracked, detail, "Something different"]
    [book] = [book for book in books if tracked.endswith(book.title)]
    assert chips[0]["payload"]["google_books_id"] == book.google_books_id


@pytest.mark.parametrize(
    "title, name",
    [
        ("India: A History", "India: A History"),
        ("The Fellowship of the Ring", "The Fellowship of the Ring"),
        ("Atomic Habits: An Easy & Proven Way to Build Good Habits", "Atomic Habits"),
        ("The Hobbit, Or, There and Back Again", "The Hobbit"),
        ("Frankenstein; or, The Modern Prometheus", "Frankenstein"),
        ("Harry Potter and the Chamber of Secrets", "Harry Potter and the…"),
    ],
)
def test_long_titles_are_shortened(title, name):
    assert _labels(_suggest(_book(title, 0)).books_to_log()) == [name]


@pytest.mark.parametrize("page_count, shorter", [(300, []), (700, ["Something shorter"])])
def test_a_long_suggestion_can_be_swapped_for_a_shorter_one(page_count, shorter):
    chips = _suggest().after_recommending(make_book(page_count=page_count))
    assert _labels(chips) == ["Add to my books", "What's it about?", *shorter, "Something different"]


@pytest.mark.parametrize(
    "reply, on_screen, first",
    [
        ("*Hyperion* is a pilgrimage in space.", [], "Track Hyperion"),
        ("If you liked *Dune*, try *Hyperion*.", [], "Track Hyperion"),
        ("You're on page **60** of *Dune*.", [], "When will I finish Dune?"),
        ("It's about a desert planet.", ["Hyperion", "Dune"], "Track Hyperion"),
        ("It's as grand as *Dune*, but funnier.", ["Hyperion"], "Track Hyperion"),
        ("*Dune* is the longer one.", ["Emma", "Hyperion"], "When will I finish Dune?"),
        ("*द हॉबिट* में 58 पन्ने बाकी हैं।", [], "When will I finish Dune?"),
        ("You're welcome!", [], "When will I finish Dune?"),
    ],
)
def test_talking_leads_on_to_the_book_they_talked_about(reply, on_screen, first):
    hyperion = make_book(title="Hyperion", google_books_id="vol_hyperion")
    found = [hyperion.model_dump(mode="json")]
    chips = _suggest(DUNE, HOBBIT, HABITS).after_talking(reply, on_screen, found)
    assert _labels(chips)[0] == first
    if first == "Track Hyperion":
        assert chips[0]["payload"]["google_books_id"] == "vol_hyperion"


@pytest.mark.parametrize(
    "reply, name",
    [
        ("*The Hobbit* is the cosier one.", "The Hobbit"),
        ("*Atomic* is a quick read.", "Atomic Habits"),
        ("*Dune* is the longer one.", "Dune"),
    ],
)
def test_talk_about_a_book_they_track_is_about_that_book(reply, name):
    started = HABITS.model_copy(update={"pages_read": 40})
    [finish, *_] = _suggest(DUNE, HOBBIT, started).after_talking(reply, [], [])
    assert finish["label"] == f"When will I finish {name}?"
    assert finish["payload"]["book_title"].startswith(name)


@pytest.mark.parametrize(
    "reply, offers",
    [
        ("That's okay. Want me to take *Dune* off your list?", True),
        ("I haven't added it—want me to?", True),
        ("If it isn't for you, would you like me to remove it?", True),
        ("You have 30 pages left. Should I log those?", True),
        ("What title, author or topic should I search for?", False),
        ("Which book do you want me to add?", False),
        ("Want me to add it? Just say so.", False),
        ("Want me to remove it, or keep it for later?", False),
    ],
)
def test_an_offer_is_answered_with_yes_or_no(reply, offers):
    chips = _suggest(DUNE).after_talking(reply, [], [])
    assert (chips == ["Yes, please", "No, thanks"]) == offers
    assert (blend(chips, ["Why not?"])[0] == "Yes, please") == offers
    assert blend(chips, ["Yes, please", "Why not?"]).count("Yes, please") == 1


def test_a_pace_nobody_reads_at_is_not_suggested():
    stats = _stats(progress=DUNE, forecast=_forecast(340, 170))
    assert _labels(_suggest(DUNE).after_stats(stats))[0] == "How many pages this week?"


def test_an_unnamed_book_can_be_picked():
    assert _labels(_suggest(DUNE).not_found(None)) == ["Dune"]
    assert _labels(_suggest().not_found(None))[0] == "I'm reading Atomic Habits"


def test_a_plan_to_read_a_book_they_track_is_about_their_reading():
    ref = {"book_title": "Dune", "google_books_id": None}
    assert _labels(_suggest(DUNE).not_saved("considering", ref, []))[0] == "When will I finish Dune?"


@pytest.mark.parametrize(
    "basis, labels",
    [
        ("considering", ["Yes, add it", "What's it about?", "What should I read next?"]),
        ("gave_up", ["Yes, remove it", "No, keep it"]),
        ("no_such_position", ["Track Emma", "Search for another book"]),
        ("plan_or_opinion", []),
    ],
)
async def test_a_question_comes_with_its_answers(basis, labels):
    shown = [make_book(title="Emma").model_dump(mode="json")]
    context = {
        "metadata": {"recent_search_results": shown},
        "suggest": _suggest(DUNE),
    }
    args = {"basis": basis, "book_title": "Sapiens", "google_books_id": "made_up"}
    result = await tools.execute_tool("log_reading", args, context)

    assert _labels(result["suggestions"]) == labels
    assert result["asks"] is bool(labels)
    for chip in result["suggestions"]:
        if isinstance(chip, dict):
            assert chip["payload"]["google_books_id"] != "made_up"


SAVE = {"label": "Undo that", "action": "undo_last_log", "payload": {}}
WEEK = {"label": "How many pages this week?", "action": "reading_stats", "payload": {}}


@pytest.mark.parametrize(
    "written, labels",
    [
        ([], ["Undo that", "How many pages this week?", "Log another book"]),
        (["Is it long?"], ["Undo that", "Is it long?", "Log another book"]),
        (["Is *Emma* long?", "Is Emma long?"], ["Undo that", "Is Emma long?", "Log another book"]),
        (["Show me more. ", "It's [title]"], ["Undo that", "Show me more", "Log another book"]),
        (["", "x" * 60], ["Undo that", "How many pages this week?", "Log another book"]),
        (["Add Emma to my list", "Undo that", "Suggest something different"],
         ["Undo that", "How many pages this week?", "Log another book"]),
        (["A?", "B?", "C?", "D?"], ["Undo that", "A?", "Log another book", "B?", "C?"]),
    ],
)
def test_written_questions_take_the_place_of_ready_made_ones(written, labels):
    assert _labels(blend([SAVE, WEEK, "Log another book"], written)) == labels


def test_a_ready_made_question_keeps_its_button():
    assert blend([SAVE, WEEK], ["Is it long?", "how many pages this week?"]) == [
        SAVE, "Is it long?", WEEK,
    ]


SHELF = [
    make_book(title="Dune", page_count=412),
    make_book(title="The Hobbit", page_count=300, authors=["J.R.R. Tolkien"]),
    make_book(title="Emma", page_count=40, authors=["Jane Austen"]),
]


PICKERS = ("Log pages", "Log another book")


class _NoNames:
    async def normalize_query(self, raw_query):
        return None


async def _tap_through(taps, monkeypatch):
    books = FakeBookRepository(books=SHELF)
    readings = FakeReadingRepository(
        page_counts={book.id: book.page_count for book in SHELF},
        titles={book.id: book.title for book in SHELF},
    )
    reading_service = ReadingService(readings, books)
    book_service = BookService(books, FakeSearchClient(SHELF), _NoNames())
    monkeypatch.setattr(tools, "get_reading_service", lambda conn: reading_service)
    monkeypatch.setattr(tools, "get_book_service", lambda conn: book_service)

    now = datetime.now(UTC)
    for book, pages, days_ago in zip(SHELF, (60, 90, 25), (1, 2, 3), strict=True):
        await readings.create_session(USER.id, book.id, pages, now - timedelta(days=days_ago))

    chips = (await Suggestions.for_reader(USER.id, reading_service)).opening()
    for tap in taps:
        [chip] = [c for c in chips if tap in _labels([c])]
        suggest = await Suggestions.for_reader(USER.id, reading_service)
        if chip in PICKERS:
            chips = suggest.books_to_log(another=chip != "Log pages")
            continue
        context = {
            "conn": None,
            "user": USER,
            "metadata": {},
            "clicked": True,
            "reading": suggest.reading,
            "suggest": suggest,
        }
        args = tools.with_exact_date(chip["payload"])
        result = await tools.execute_tool(chip["action"], args, context)
        assert result["elements"][0]["style"] in ("default", "success"), (taps, result)
        chips = result["suggestions"]
        chips = chips("") if callable(chips) else chips
        assert tap not in _labels(chips), taps
    return chips


async def test_every_button_works_and_leads_somewhere_new(monkeypatch):
    monkeypatch.setattr(FakeReadingRepository, "get_all_progress", _latest_first)
    paths, tried = [[]], 0
    while paths:
        path = paths.pop()
        chips = await _tap_through(path, monkeypatch)
        assert len(set(_labels(chips))) == len(chips), path
        buttons = _labels(c for c in chips if isinstance(c, dict) or c in PICKERS)
        tried += len(buttons)
        if len(path) < 5:
            paths += [[*path, label] for label in buttons]
    assert tried > 100


_get_all_progress = FakeReadingRepository.get_all_progress


async def _latest_first(self, user_id):
    books = await _get_all_progress(self, user_id)
    return sorted(books, key=lambda book: book.last_read_date, reverse=True)


async def test_a_failed_search_can_be_tried_again(monkeypatch):
    class _Down(FakeSearchClient):
        async def search_books(self, *args, **kwargs):
            raise ExternalServiceError("Google Books", "It's busy.")

    service = BookService(FakeBookRepository(), _Down(), None)
    monkeypatch.setattr(tools, "get_book_service", lambda conn: service)
    context = {"conn": None, "metadata": {}, "suggest": _suggest(DUNE)}
    result = await tools.execute_tool("search_books", {"query": "Dune"}, context)
    assert result["suggestions"] == AFTER_ERROR


async def test_a_page_asks_for_its_opening_suggestions():
    service = ReadingService(FakeReadingRepository(), FakeBookRepository())
    app.dependency_overrides = {
        get_current_user: lambda: USER,
        get_reading_service: lambda: service,
    }
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            reply = await client.get("/chat/suggestions")
    finally:
        app.dependency_overrides = {}

    assert reply.status_code == 200
    assert reply.json()[0] == "I'm reading Atomic Habits"

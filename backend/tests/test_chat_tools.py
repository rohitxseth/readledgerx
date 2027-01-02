"""
Tests for the chat tool helpers that carry book identity between turns.

These are the seam behind the edition-mismatch bug: search results have to
survive into the next turn, and action buttons have to name the volume they
refer to rather than just its title.
"""

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest

from app.chat import tools, ui
from app.chat.suggestions import Suggestions
from app.chat.tools import (
    TryAgain,
    _compact_search_results,
    _describe_stats,
    _parse_date,
    _recent_results,
    _volume_id,
    as_meant,
)
from app.core.exceptions import BusinessLogicError, ExternalServiceError
from app.schemas.models import BookPages, BookProgress, Forecast, ReadingStats
from app.services.book_service import BookService
from tests.conftest import FakeBookRepository, FakeSearchClient, make_book


def _context(**more) -> dict:
    context = {"conn": None, "metadata": {}, "reading": [], "said": "", "last_log": {}, **more}
    return {"suggest": Suggestions(context["reading"], {}), **context}


class _NoOpIntelligence:
    async def normalize_query(self, raw_query):
        return None

    async def select_best_match(self, raw_query, results):
        return results[0] if results else None


# ---------------------------------------------------------------------------
# _compact_search_results — what gets stored in session metadata
# ---------------------------------------------------------------------------

def test_compact_truncates_long_descriptions():
    """Descriptions are the only unbounded field, so they're capped not dropped."""
    book = make_book(title="Dune")
    book.description = "x" * 5000

    [compacted] = _compact_search_results([book])

    assert len(compacted["description"]) <= 1001  # cap plus the ellipsis
    assert compacted["description"].endswith("…")
    assert compacted["title"] == "Dune"
    assert compacted["google_books_id"] == book.google_books_id


def test_compact_keeps_short_descriptions_intact():
    """A book stored from a remembered result shouldn't lose its blurb."""
    book = make_book(title="Dune")
    book.description = "A desert planet."

    [compacted] = _compact_search_results([book])

    assert compacted["description"] == "A desert planet."


def test_compact_handles_missing_description():
    book = make_book(title="Dune")
    book.description = None
    assert _compact_search_results([book])[0]["description"] is None


def test_compact_preserves_the_fields_tracking_needs():
    book = make_book(title="The Fountainhead", page_count=740)
    [compacted] = _compact_search_results([book])

    assert compacted["page_count"] == 740
    assert compacted["authors"] == book.authors
    assert compacted["id"] == str(book.id)


async def test_compacted_payload_round_trips_into_a_resolved_book():
    """The stored shape must be rebuildable, or the whole fix is inert."""
    shown = make_book(title="The Fountainhead", google_books_id="vol_740", page_count=740)
    repo = FakeBookRepository()
    service = BookService(
        repo=repo,
        search_client=FakeSearchClient(results=[]),
        intelligence=_NoOpIntelligence(),
    )

    stored = _compact_search_results([shown])
    result = await service.resolve_book("The Fountainhead", recent_results=stored)

    assert result is not None
    assert result.google_books_id == "vol_740"
    assert result.page_count == 740


# ---------------------------------------------------------------------------
# _recent_results — reading them back off the tool context
# ---------------------------------------------------------------------------

def test_recent_results_read_from_metadata():
    ctx = {"metadata": {"recent_search_results": [{"title": "Dune"}]}}
    assert _recent_results(ctx) == [{"title": "Dune"}]


def test_recent_results_default_to_empty():
    assert _recent_results(_context()) == []


# ---------------------------------------------------------------------------
# Action button payloads
# ---------------------------------------------------------------------------

def test_a_clicked_button_names_its_own_volume():
    assert _volume_id({"google_books_id": "vol_dune"}, _context(clicked=True)) == "vol_dune"


SHOWN = {"metadata": {"recent_search_results": [{"google_books_id": "vol_2"}]}}


def test_an_id_from_the_list_on_screen_is_used():
    assert _volume_id({"google_books_id": "vol_2"}, SHOWN) == "vol_2"


@pytest.mark.parametrize("args", [{"google_books_id": "made_up"}, {}])
def test_an_id_that_was_never_shown_is_ignored(args):
    assert _volume_id(args, SHOWN) is None


def _meant(said="", last_log=None, **changes) -> str:
    args = {"basis": "read_it", "action": "replace", "book_title": "Dune", "pages": 20, "date": "2026-12-31"}
    context = {"said": said, "reading": [], "last_log": last_log or {}}
    return as_meant({**args, **changes}, context)["action"]


def _logged(title="Dune", action="add", failed=False) -> dict:
    return {"args": {"book_title": title, "action": action, "date": "2026-12-31"}, "failed": failed}


@pytest.mark.parametrize("changes, action", [
    ({}, "replace"),
    ({"date": "2026-12-26"}, "add"),
    ({"date": "2026-12-26", "pages": None, "percentage": 100}, "set"),
    ({"date": "2026-12-26", "basis": "correction"}, "replace"),
    ({"date": "2026-12-26", "action": "set"}, "set"),
])
def test_reading_on_another_day_never_replaces_the_last_entry(changes, action):
    assert _meant(last_log=_logged(), **changes) == action


@pytest.mark.parametrize("said, changes, action", [
    ("I read 20 pages of Emma", {"book_title": "Emma"}, "add"),
    ("Emma के २० पन्ने पढ़े", {"book_title": "Emma"}, "add"),
    ("oops, I meant Emma", {"book_title": "Emma"}, "replace"),
    ("no, 20 pages of Emma", {"book_title": "Emma", "basis": "correction"}, "replace"),
    ("make that 20", {}, "replace"),
])
def test_pages_of_another_book_never_replace_the_last_entry(said, changes, action):
    assert _meant(said, _logged(), **changes) == action


@pytest.mark.parametrize("attempt", ["add", "set", "reduce", "remove", "replace"])
def test_correcting_something_that_was_not_saved_tries_it_again(attempt):
    last_log = _logged(action=attempt, failed=True)
    assert _meant("sorry, 20", last_log, basis="correction") == attempt


def test_correcting_something_that_was_undone_is_a_new_entry():
    assert _meant("I meant 20", {"failed": True}, basis="correction") == "add"


def test_only_the_book_was_wrong_so_the_amount_stays():
    logged = {"args": {"book_title": "Dune", "pages": 20, "date": "2026-12-31"}}
    args = {"basis": "correction", "action": "replace", "book_title": "Emma", "date": "2026-12-31"}

    assert as_meant(args, {"said": "I meant Emma", "last_log": logged})["pages"] == 20
    assert "pages" not in as_meant({**args, "book_title": "Dune"}, {"said": "less", "last_log": logged})


def test_a_first_entry_has_nothing_to_replace():
    assert _meant() == "add"


@pytest.mark.parametrize("said, saved", [
    ("today", "2027-01-01"),
    ("yesterday", "2026-12-31"),
    ("2026-12-25", "2026-12-25"),
])
def test_today_and_yesterday_become_dates_before_they_are_used(monkeypatch, said, saved):
    class NewYear(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2027, 1, 1, tzinfo=tz)

    monkeypatch.setattr(tools, "datetime", NewYear)
    assert as_meant({"pages": 20, "date": said}, {}) == {"pages": 20, "date": saved}


def test_a_call_without_a_date_is_left_alone():
    assert as_meant({"pages": 20}, {}) == {"pages": 20}


def test_dates_the_llm_works_out_are_kept():
    assert _parse_date("2026-12-20") == date(2026, 12, 20)


@pytest.mark.parametrize("missing", [None, ""])
def test_no_date_means_today_by_default(missing):
    assert _parse_date(missing) is None


def test_a_date_it_cannot_read_is_never_saved_as_today():
    with pytest.raises(BusinessLogicError, match="YYYY-MM-DD"):
        _parse_date("last Monday")


def _patch_search(monkeypatch, results):
    """Route execute_search_books at a fake client via the composition root."""
    client = FakeSearchClient(results=results)
    service = BookService(
        repo=FakeBookRepository(), search_client=client, intelligence=_NoOpIntelligence()
    )
    monkeypatch.setattr(tools, "get_book_service", lambda conn: service)
    return client


@pytest.mark.parametrize("query, search_by", [
    ("sci-fi", None),
    ("Ayn Rand", "author"),
    ("stoicism", None),
])
async def test_genuine_searches_still_return_results(monkeypatch, query, search_by):
    found = make_book(title="A Real Result")
    client = _patch_search(monkeypatch, results=[found])

    context = _context()
    result = await tools.execute_search_books({"query": query, "search_by": search_by}, context)

    assert client.last_query == query
    book_lists = [el for el in result["elements"] if el["type"] == "book_list"]
    assert book_lists and book_lists[0]["books"][0]["title"] == "A Real Result"
    assert _recent_results(context)[0]["title"] == "A Real Result"


async def test_a_question_about_a_book_is_not_a_search(monkeypatch):
    client = _patch_search(monkeypatch, results=[])
    with pytest.raises(TryAgain, match="Answer from what you know"):
        await tools.execute_search_books(
            {"basis": "asked_about_a_book", "query": "Dune"}, _context()
        )
    assert client.last_query is None


async def test_how_long_a_book_is_gets_looked_up_and_told_in_words(monkeypatch):
    _patch_search(monkeypatch, results=[make_book(title="War and Peace", page_count=1392)])
    args = {"basis": "asked_how_long", "query": "War and Peace"}

    result = await tools.execute_tool("search_books", args, _context())

    assert result["in_words"] and not result["failed"]
    assert "1392 pages" in ui.on_screen(result["elements"])


async def test_a_length_nobody_knows_is_left_out(monkeypatch):
    _patch_search(monkeypatch, results=[make_book(title="Dune", page_count=0)])
    result = await tools.execute_tool("search_books", {"query": "Dune"}, _context())

    assert "pages" not in ui.on_screen(result["elements"])


def _pick(title, author, pitch="It fits.") -> dict:
    return {"title": title, "author": author, "pitch": pitch}


def _shown(result: dict) -> list[str]:
    lists = [el for el in result["elements"] if el["type"] == "book_list"]
    return [book["title"] for book in lists[0]["books"]] if lists else []


HYPERION = make_book(title="Hyperion", authors=["Dan Simmons"], description="Google's blurb")


async def test_one_suggestion_gives_its_reason_once(monkeypatch):
    _patch_search(monkeypatch, results=[HYPERION])
    context = _context()
    result = await tools.execute_recommend_books(
        {"books": [_pick("Hyperion", "Dan Simmons", "Try *Hyperion*. ")]}, context
    )

    assert result["suggests"]
    assert result["elements"][0]["content"] == "Try *Hyperion*."
    assert _shown(result) == ["Hyperion"]
    assert result["elements"][1]["books"][0]["description"] is None
    [remembered] = _recent_results(context)
    assert remembered["description"] == "Google's blurb"


@pytest.mark.parametrize("first", ["Hyperion", "The Sand Kings of Mars"])
async def test_they_get_one_book_unless_they_ask_for_more(monkeypatch, first):
    books = [make_book(title=title, authors=["Dan Simmons"]) for title in ["Hyperion", "Ilium"]]
    _patch_search(monkeypatch, results=books)
    result = await tools.execute_recommend_books(
        {"how_many": 1, "books": [_pick(first, "Dan Simmons"), _pick("Ilium", "Dan Simmons")]},
        _context(),
    )

    assert result["suggests"]
    assert _shown(result) == ["Hyperion" if first == "Hyperion" else "Ilium"]


async def test_a_suggestion_can_be_added_with_one_tap(monkeypatch):
    _patch_search(monkeypatch, results=[HYPERION])
    result = await tools.execute_recommend_books(
        {"books": [_pick("Hyperion", "Dan Simmons")]}, _context()
    )

    assert result["suggestions"][0] == {
        "label": "Add to my books",
        "action": "start_tracking",
        "payload": {
            "basis": "asked_to_add",
            "book_title": "Hyperion",
            "google_books_id": HYPERION.google_books_id,
        },
    }


@pytest.mark.parametrize(
    "written, kept",
    [(["Is it long?"], ["Is it long?"]), ([None, "Is it long?"], ["Is it long?"]), ("Is it long?", [])],
)
async def test_a_suggestion_passes_on_what_they_may_ask_next(monkeypatch, written, kept):
    _patch_search(monkeypatch, results=[HYPERION])
    result = await tools.execute_recommend_books(
        {"books": [{**_pick("Hyperion", "Dan Simmons"), "next_messages": written}]}, _context()
    )
    assert result["next_messages"] == kept


@pytest.mark.parametrize("books", [[], ["Hyperion"], "Hyperion", None])
async def test_a_suggestion_without_its_details_is_asked_for_again(monkeypatch, books):
    _patch_search(monkeypatch, results=[HYPERION])
    with pytest.raises(TryAgain, match="You named no books"):
        await tools.execute_recommend_books({"books": books}, _context())


async def test_several_suggestions_carry_their_own_reasons(monkeypatch):
    books = [make_book(title=title, authors=["A. Writer"]) for title in ["Emma", "Persuasion"]]
    _patch_search(monkeypatch, results=books)
    result = await tools.execute_recommend_books(
        {
            "how_many": 2,
            "books": [_pick(book.title, "A. Writer", f"*{book.title}* is a joy.") for book in books],
        },
        _context(),
    )

    assert not result["suggests"]
    assert [book["description"] for book in result["elements"][1]["books"]] == [
        "Emma is a joy.", "Persuasion is a joy.",
    ]


async def test_an_invented_book_is_dropped(monkeypatch):
    _patch_search(monkeypatch, results=[HYPERION])
    result = await tools.execute_recommend_books(
        {
            "how_many": 2,
            "books": [_pick("The Sand Kings of Mars", "Dan Simmons"), _pick("Hyperion", "Dan Simmons")],
        },
        _context(),
    )
    assert _shown(result) == ["Hyperion"]


async def test_a_book_they_already_track_asks_for_another(monkeypatch):
    _patch_search(monkeypatch, results=[HYPERION])
    with pytest.raises(TryAgain, match="already track that. Suggest a different book"):
        await tools.execute_recommend_books(
            {"books": [_pick("Hyperion", "Dan Simmons")]},
            _context(reading=[_progress(title="Hyperion")]),
        )


async def test_at_most_five_are_shown(monkeypatch):
    books = [make_book(title=f"Book {word}", authors=["A. Writer"]) for word in ["One", "Two", "Three", "Four", "Five", "Six"]]
    _patch_search(monkeypatch, results=books)
    context = _context()
    result = await tools.execute_recommend_books(
        {"how_many": 6, "books": [_pick(book.title, "A. Writer") for book in books]}, context
    )
    assert _shown(result) == ["Book One", "Book Two", "Book Three", "Book Four", "Book Five"]
    assert len(_recent_results(context)) == 5


async def test_a_suggestion_nobody_can_check_is_never_shown(monkeypatch):
    client = _patch_search(monkeypatch, results=[])

    async def down(*args, **kwargs):
        raise ExternalServiceError("Google Books", "Rate limit exceeded.")

    monkeypatch.setattr(client, "search_books", down)
    with pytest.raises(TryAgain, match="wasn't found. Suggest a different book"):
        await tools.execute_recommend_books(
            {"books": [_pick("Hyperion", "Dan Simmons")]}, _context()
        )


def _progress(title="Dune", pages_read=60, total_pages=412) -> BookProgress:
    return BookProgress(
        book_id=uuid.uuid4(),
        title=title,
        authors=["Frank Herbert"],
        total_pages=total_pages,
        pages_read=pages_read,
        progress_percentage=round(pages_read / total_pages * 100, 2),
        last_read_date=datetime.now(UTC),
    )


def _stats(**overrides) -> ReadingStats:
    fields = {
        "period": "this_week",
        "pages": 107,
        "days_read": 2,
        "pages_per_day": 36,
        "books": [BookPages(title="The Hobbit", pages=73), BookPages(title="Dune", pages=34)],
    }
    return ReadingStats(**{**fields, **overrides})


def test_stats_name_the_period_the_total_and_each_book():
    assert _describe_stats(_stats(), {}) == (
        "**107 pages** this week, read on 2 days: The Hobbit 73, Dune 34. "
        "That averages 36 a day."
    )


def test_an_empty_period_says_so():
    empty = _stats(period="last_month", pages=0, days_read=0, pages_per_day=0, books=[])
    assert _describe_stats(empty, {}) == "No pages logged last month."


@pytest.mark.parametrize("args, sentence", [
    ({}, "At your recent pace of about 27 pages a day, the last 134 would take about 5 days, until around **{}**."),
    ({"pages_per_day": 27}, "At 27 pages a day, the last 134 would take about 5 days, until around **{}**."),
    ({"finish_by": "a date"}, "Finishing the last 134 by **{}** takes about 27 pages a day."),
])
def test_a_forecast_says_what_it_is_based_on(args, sentence):
    finish = datetime.now(UTC).date() + timedelta(days=5)
    forecast = Forecast(pages_left=134, pages_per_day=27, days=5, finish_on=finish)
    described = _describe_stats(_stats(progress=_progress(), forecast=forecast), args)
    assert described.endswith(sentence.format(f"{finish.day} {finish:%B %Y}"))


@pytest.mark.parametrize("days_from_now, sentence", [
    (0, "At 60 pages a day, the last 18 fit into one day, so it could be finished **today**."),
    (1, "At 60 pages a day, the last 18 would take about 1 day, until around **{}**."),
])
def test_a_book_that_fits_into_one_day_can_be_finished_today(days_from_now, sentence):
    finish = datetime.now(UTC).date() + timedelta(days=days_from_now)
    forecast = Forecast(pages_left=18, pages_per_day=60, days=1, finish_on=finish)
    described = _describe_stats(
        _stats(progress=_progress(), forecast=forecast), {"pages_per_day": 60}
    )
    assert described.endswith(sentence.format(f"{finish.day} {finish:%B %Y}"))


def test_no_recent_reading_means_no_guess():
    assert "no pace to go on" in _describe_stats(_stats(progress=_progress()), {})


def test_a_finished_book_needs_no_forecast():
    finished = _progress(pages_read=412)
    assert "pace" not in _describe_stats(_stats(progress=finished), {})

"""
Tests for the chat tool helpers that carry book identity between turns.

These are the seam behind the edition-mismatch bug: search results have to
survive into the next turn, and action buttons have to name the volume they
refer to rather than just its title.
"""

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest

from app.chat import tools
from app.chat.tools import (
    TryAgain,
    _book_ref,
    _compact_search_results,
    _describe_stats,
    _listed_volume_id,
    _log_action,
    _parse_date,
    _preferred_volume_id,
    _recent_results,
)
from app.core.exceptions import BusinessLogicError, ExternalServiceError
from app.schemas.models import BookPages, BookProgress, Forecast, ReadingStats
from app.services.book_service import BookService
from tests.conftest import FakeBookRepository, FakeSearchClient, make_book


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


def test_compact_caps_the_number_of_results():
    books = [make_book(title=f"Book {i}") for i in range(25)]
    assert len(_compact_search_results(books)) == 10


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
    assert _recent_results(None) == []
    assert _recent_results({}) == []
    assert _recent_results({"metadata": {}}) == []
    assert _recent_results({"metadata": None}) == []


def test_recent_results_tolerate_bad_shapes():
    """Metadata is user-adjacent JSON; a wrong type must not crash a turn."""
    assert _recent_results({"metadata": "not a dict"}) == []
    assert _recent_results({"metadata": {"recent_search_results": "nope"}}) == []


# ---------------------------------------------------------------------------
# Action button payloads
# ---------------------------------------------------------------------------

def test_book_ref_pins_the_volume_id():
    book = make_book(title="Dune", google_books_id="vol_dune")
    assert _book_ref(book) == {"book_title": "Dune", "google_books_id": "vol_dune"}


def test_book_ref_omits_missing_volume_id():
    book = make_book(title="Dune", google_books_id=None)
    assert _book_ref(book) == {"book_title": "Dune"}


def test_preferred_volume_id_read_from_clicked_action():
    args = {
        "book_title": "Dune",
        "action_data": {"action": "log_reading", "payload": {"google_books_id": "vol_dune"}},
    }
    assert _preferred_volume_id(args) == "vol_dune"


def test_preferred_volume_id_absent_without_an_action():
    assert _preferred_volume_id({"book_title": "Dune"}) is None
    assert _preferred_volume_id({}) is None
    assert _preferred_volume_id(None) is None
    assert _preferred_volume_id({"action_data": {"payload": {}}}) is None


def test_button_payload_feeds_preferred_volume_id():
    """The payload a button emits is the payload a click hands back."""
    book = make_book(title="Dune", google_books_id="vol_dune")
    clicked = {"action_data": {"action": "log_reading", "payload": _book_ref(book)}}
    assert _preferred_volume_id(clicked) == "vol_dune"


SHOWN = {"metadata": {"recent_search_results": [{"google_books_id": "vol_2"}]}}


def test_an_id_from_the_list_on_screen_is_used():
    assert _listed_volume_id({"google_books_id": "vol_2"}, SHOWN) == "vol_2"


@pytest.mark.parametrize("args", [{"google_books_id": "made_up"}, {}])
def test_an_id_that_was_never_shown_is_ignored(args):
    assert _listed_volume_id(args, SHOWN) is None


@pytest.mark.parametrize("changes, action", [
    ({}, "replace"),
    ({"date": "2026-12-26"}, "add"),
    ({"date": "2026-12-26", "pages": None, "percentage": 100}, "set"),
    ({"date": "2026-12-26", "basis": "correction"}, "replace"),
    ({"date": "2026-12-26", "action": "set"}, "set"),
])
def test_reading_on_another_day_never_replaces_the_last_entry(changes, action):
    args = {"basis": "read_it", "action": "replace", "pages": 17, "date": "2026-12-31", **changes}
    assert _log_action(args, {"last_log": {"date": "2026-12-31"}}) == action


def test_a_first_entry_has_nothing_to_replace():
    args = {"basis": "read_it", "action": "replace", "pages": 17, "date": "2026-12-31"}
    assert _log_action(args, {"last_log": {}}) == "add"


def test_dates_the_llm_works_out_are_kept():
    assert _parse_date("2026-12-20").date() == date(2026, 12, 20)


def test_yesterday_is_understood():
    assert _parse_date("yesterday").date() == (datetime.now(UTC) - timedelta(days=1)).date()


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

    result = await tools.execute_search_books(
        {"query": query, "search_by": search_by}, {"conn": None}
    )

    assert client.last_query == query
    book_lists = [el for el in result["elements"] if el["type"] == "book_list"]
    assert book_lists and book_lists[0]["books"][0]["title"] == "A Real Result"
    assert result["metadata_updates"]["recent_search_results"]


async def test_a_question_about_a_book_is_not_a_search(monkeypatch):
    client = _patch_search(monkeypatch, results=[])
    with pytest.raises(TryAgain, match="Answer from what you know"):
        await tools.execute_search_books(
            {"basis": "asked_about_a_book", "query": "Dune"}, {"conn": None}
        )
    assert client.last_query is None


def _pick(title, author, pitch="It fits.") -> dict:
    return {"title": title, "author": author, "pitch": pitch}


def _shown(result: dict) -> list[str]:
    lists = [el for el in result["elements"] if el["type"] == "book_list"]
    return [book["title"] for book in lists[0]["books"]] if lists else []


HYPERION = make_book(title="Hyperion", authors=["Dan Simmons"], description="Google's blurb")


async def test_one_suggestion_gives_its_reason_once(monkeypatch):
    _patch_search(monkeypatch, results=[HYPERION])
    result = await tools.execute_recommend_books(
        {"books": [_pick("Hyperion", "Dan Simmons", "Try *Hyperion*. ")]}, {"conn": None}
    )

    assert result["suggests"]
    assert result["elements"][0]["content"] == "Try *Hyperion*."
    assert _shown(result) == ["Hyperion"]
    assert result["elements"][1]["books"][0]["description"] is None
    [remembered] = result["metadata_updates"]["recent_search_results"]
    assert remembered["description"] == "Google's blurb"


@pytest.mark.parametrize("first", ["Hyperion", "The Sand Kings of Mars"])
async def test_they_get_one_book_unless_they_ask_for_more(monkeypatch, first):
    books = [make_book(title=title, authors=["Dan Simmons"]) for title in ["Hyperion", "Ilium"]]
    _patch_search(monkeypatch, results=books)
    result = await tools.execute_recommend_books(
        {"how_many": 1, "books": [_pick(first, "Dan Simmons"), _pick("Ilium", "Dan Simmons")]},
        {"conn": None},
    )

    assert result["suggests"]
    assert _shown(result) == ["Hyperion" if first == "Hyperion" else "Ilium"]


async def test_a_suggestion_can_be_added_with_one_tap(monkeypatch):
    _patch_search(monkeypatch, results=[HYPERION])
    result = await tools.execute_recommend_books(
        {"books": [_pick("Hyperion", "Dan Simmons")]}, {"conn": None}
    )

    assert result["suggestions"][0] == {
        "label": "Add to my books",
        "action": "start_tracking",
        "payload": {"book_title": "Hyperion", "google_books_id": HYPERION.google_books_id},
    }


async def test_several_suggestions_carry_their_own_reasons(monkeypatch):
    books = [make_book(title=title, authors=["A. Writer"]) for title in ["Emma", "Persuasion"]]
    _patch_search(monkeypatch, results=books)
    result = await tools.execute_recommend_books(
        {
            "how_many": 2,
            "books": [_pick(book.title, "A. Writer", f"*{book.title}* is a joy.") for book in books],
        },
        {"conn": None},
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
        {"conn": None},
    )
    assert _shown(result) == ["Hyperion"]


async def test_a_book_they_already_track_asks_for_another(monkeypatch):
    _patch_search(monkeypatch, results=[HYPERION])
    with pytest.raises(TryAgain, match="already track that. Suggest a different book"):
        await tools.execute_recommend_books(
            {"books": [_pick("Hyperion", "Dan Simmons")]},
            {"conn": None, "reading": [_progress(title="Hyperion")]},
        )


async def test_at_most_three_are_shown(monkeypatch):
    books = [make_book(title=f"Book {word}", authors=["A. Writer"]) for word in ["One", "Two", "Three", "Four"]]
    _patch_search(monkeypatch, results=books)
    result = await tools.execute_recommend_books(
        {"how_many": 4, "books": [_pick(book.title, "A. Writer") for book in books]}, {"conn": None}
    )
    assert _shown(result) == ["Book One", "Book Two", "Book Three"]
    assert len(result["metadata_updates"]["recent_search_results"]) == 3


async def test_a_suggestion_nobody_can_check_is_never_shown(monkeypatch):
    client = _patch_search(monkeypatch, results=[])

    async def down(*args, **kwargs):
        raise ExternalServiceError("Google Books", "Rate limit exceeded.")

    monkeypatch.setattr(client, "search_books", down)
    with pytest.raises(TryAgain, match="wasn't found. Suggest a different book"):
        await tools.execute_recommend_books(
            {"books": [_pick("Hyperion", "Dan Simmons")]}, {"conn": None}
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
    forecast = Forecast(pages_left=134, pages_per_day=27, finish_on=finish)
    described = _describe_stats(_stats(progress=_progress(), forecast=forecast), args)
    assert described.endswith(sentence.format(f"{finish.day} {finish:%B %Y}"))


def test_no_recent_reading_means_no_guess():
    assert "no pace to go on" in _describe_stats(_stats(progress=_progress()), {})


def test_a_finished_book_needs_no_forecast():
    finished = _progress(pages_read=412)
    assert "pace" not in _describe_stats(_stats(progress=finished), {})

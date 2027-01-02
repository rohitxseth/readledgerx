"""
Tests for ReadingService — the business logic layer for reading progress.

ReadingService sits between routers and repositories. It should not know
about SQL or HTTP. All DB access goes through the fake repo.
"""

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest

from app.core.exceptions import BusinessLogicError, EntityNotFoundError
from app.services.reading_service import ReadingService
from tests.conftest import FakeBookRepository, FakeReadingRepository, make_book


def _make_service(reading_repo=None, book_repo=None):
    return ReadingService(
        reading_repo=reading_repo or FakeReadingRepository(),
        book_repo=book_repo or FakeBookRepository(),
    )


async def test_add_session_stores_pages():
    user_id = uuid.uuid4()
    book_id = uuid.uuid4()
    reading_repo = FakeReadingRepository()

    svc = _make_service(reading_repo=reading_repo)
    session = await svc.add_reading_session(user_id, book_id, pages_read=50)

    assert session.pages_read == 50
    assert len(reading_repo._sessions) == 1


async def test_get_book_progress_aggregates_sessions():
    user_id = uuid.uuid4()
    book_id = uuid.uuid4()
    reading_repo = FakeReadingRepository()

    svc = _make_service(reading_repo=reading_repo)
    await svc.add_reading_session(user_id, book_id, pages_read=30)
    await svc.add_reading_session(user_id, book_id, pages_read=20)

    progress = await svc.get_book_progress(user_id, book_id)
    assert progress is not None
    assert progress.pages_read == 50


async def test_get_book_progress_returns_none_when_no_sessions():
    svc = _make_service()
    progress = await svc.get_book_progress(uuid.uuid4(), uuid.uuid4())
    assert progress is None


async def test_get_all_progress_returns_all_books():
    user_id = uuid.uuid4()
    book_a = uuid.uuid4()
    book_b = uuid.uuid4()
    reading_repo = FakeReadingRepository()

    svc = _make_service(reading_repo=reading_repo)
    await svc.add_reading_session(user_id, book_a, pages_read=10)
    await svc.add_reading_session(user_id, book_b, pages_read=20)

    all_progress = await svc.get_all_progress(user_id)
    book_ids = {p.book_id for p in all_progress}
    assert book_ids == {book_a, book_b}


async def test_sessions_for_different_users_are_isolated():
    user_a = uuid.uuid4()
    user_b = uuid.uuid4()
    book_id = uuid.uuid4()
    reading_repo = FakeReadingRepository()

    svc = _make_service(reading_repo=reading_repo)
    await svc.add_reading_session(user_a, book_id, pages_read=100)
    await svc.add_reading_session(user_b, book_id, pages_read=50)

    progress_a = await svc.get_book_progress(user_a, book_id)
    progress_b = await svc.get_book_progress(user_b, book_id)

    assert progress_a.pages_read == 100
    assert progress_b.pages_read == 50


# ---------------------------------------------------------------------------
# Ranking and limiting
#
# Regression cover for "what is my most read book?" returning the whole list:
# the agent had no way to rank, so it fell back to an unsorted show_progress.
# ---------------------------------------------------------------------------

async def test_sort_by_pages_read_ranks_highest_first():
    user = uuid.uuid4()
    small, big, mid = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    repo = FakeReadingRepository()

    svc = _make_service(reading_repo=repo)
    await svc.add_reading_session(user, small, pages_read=50)
    await svc.add_reading_session(user, big, pages_read=200)
    await svc.add_reading_session(user, mid, pages_read=120)

    ranked = await svc.get_all_progress(user, sort_by="pages_read")
    assert [p.pages_read for p in ranked] == [200, 120, 50]


async def test_limit_returns_only_the_top_result():
    """"What is my most read book?" is sort_by + limit=1."""
    user = uuid.uuid4()
    small, big = uuid.uuid4(), uuid.uuid4()
    repo = FakeReadingRepository()

    svc = _make_service(reading_repo=repo)
    await svc.add_reading_session(user, small, pages_read=50)
    await svc.add_reading_session(user, big, pages_read=200)

    top = await svc.get_all_progress(user, sort_by="pages_read", limit=1)
    assert len(top) == 1
    assert top[0].book_id == big


async def test_percent_complete_ranks_differently_from_pages_read():
    """The two rankings must genuinely differ, or sort_by is decorative."""
    user = uuid.uuid4()
    short_book, long_book = uuid.uuid4(), uuid.uuid4()
    repo = FakeReadingRepository(page_counts={short_book: 100, long_book: 1000})

    svc = _make_service(reading_repo=repo)
    await svc.add_reading_session(user, short_book, pages_read=90)   # 90%
    await svc.add_reading_session(user, long_book, pages_read=300)   # 30%

    by_pages = await svc.get_all_progress(user, sort_by="pages_read", limit=1)
    by_percent = await svc.get_all_progress(user, sort_by="percent_complete", limit=1)

    assert by_pages[0].book_id == long_book
    assert by_percent[0].book_id == short_book


async def test_sort_by_last_read_ranks_most_recent_first():
    """"What did I read most recently?"."""
    user = uuid.uuid4()
    stale, fresh = uuid.uuid4(), uuid.uuid4()
    repo = FakeReadingRepository()

    svc = _make_service(reading_repo=repo)
    await svc.add_reading_session(
        user, stale, pages_read=10,
        session_date=datetime.now(UTC) - timedelta(days=10),
    )
    await svc.add_reading_session(
        user, fresh, pages_read=10,
        session_date=datetime.now(UTC),
    )

    top = await svc.get_all_progress(user, sort_by="last_read", limit=1)
    assert top[0].book_id == fresh


async def test_closest_to_finishing_excludes_completed_books():
    """"Which book am I closest to finishing?" = filter + sort + limit."""
    user = uuid.uuid4()
    done, nearly, early = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    repo = FakeReadingRepository(
        page_counts={done: 100, nearly: 100, early: 100}
    )

    svc = _make_service(reading_repo=repo)
    await svc.add_reading_session(user, done, pages_read=100)    # 100%
    await svc.add_reading_session(user, nearly, pages_read=80)   # 80%
    await svc.add_reading_session(user, early, pages_read=10)    # 10%

    top = await svc.get_all_progress(
        user, filter_by="in_progress", sort_by="percent_complete", limit=1
    )
    assert len(top) == 1
    assert top[0].book_id == nearly


async def test_unknown_sort_by_is_ignored_not_fatal():
    """The LLM fills these in; an unexpected value must not raise."""
    user = uuid.uuid4()
    repo = FakeReadingRepository()

    svc = _make_service(reading_repo=repo)
    await svc.add_reading_session(user, uuid.uuid4(), pages_read=10)
    await svc.add_reading_session(user, uuid.uuid4(), pages_read=20)

    assert len(await svc.get_all_progress(user, sort_by="bogus_field")) == 2


async def test_non_positive_limit_returns_everything():
    """limit=0 should not silently blank the user's shelf."""
    user = uuid.uuid4()
    repo = FakeReadingRepository()

    svc = _make_service(reading_repo=repo)
    await svc.add_reading_session(user, uuid.uuid4(), pages_read=10)
    await svc.add_reading_session(user, uuid.uuid4(), pages_read=20)

    assert len(await svc.get_all_progress(user, limit=0)) == 2
    assert len(await svc.get_all_progress(user, limit=None)) == 2


async def test_last_read_breaks_same_day_ties_by_session_time():
    """read_on is a DATE, so two books read today tie on it.

    Ordering must fall through to the newest session timestamp, otherwise
    "what did I read most recently?" returns an arbitrary book whenever the
    user logged more than one book on the same day.
    """
    user = uuid.uuid4()
    earlier, later = uuid.uuid4(), uuid.uuid4()
    repo = FakeReadingRepository()
    same_day = datetime.now(UTC)

    svc = _make_service(reading_repo=repo)
    await svc.add_reading_session(user, earlier, pages_read=10, session_date=same_day)
    await svc.add_reading_session(user, later, pages_read=10, session_date=same_day)

    ranked = await svc.get_all_progress(user, sort_by="last_read")

    # Same calendar day, so the date alone cannot separate them.
    assert ranked[0].last_read_date == ranked[1].last_read_date
    assert ranked[0].book_id == later


async def test_last_read_still_prefers_a_newer_day_over_a_later_session():
    """A book read yesterday must not outrank one read today."""
    user = uuid.uuid4()
    yesterday_book, today_book = uuid.uuid4(), uuid.uuid4()
    repo = FakeReadingRepository()

    svc = _make_service(reading_repo=repo)
    # Logged second, but read on an older date.
    await svc.add_reading_session(
        user, today_book, pages_read=10, session_date=datetime.now(UTC)
    )
    await svc.add_reading_session(
        user, yesterday_book, pages_read=10,
        session_date=datetime.now(UTC) - timedelta(days=1),
    )

    top = await svc.get_all_progress(user, sort_by="last_read", limit=1)
    assert top[0].book_id == today_book


# ---------------------------------------------------------------------------
# Operations moved out of the chat tool layer
# ---------------------------------------------------------------------------

def _service_with(book):
    repo = FakeReadingRepository(page_counts={book.id: book.page_count}, titles={book.id: book.title})
    return _make_service(reading_repo=repo, book_repo=FakeBookRepository(books=[book])), repo


async def test_set_progress_to_page_zero_is_allowed():
    """The old tool checked `if not pages`, so 0 read as "missing" and a reset
    to the start was impossible. set 0 is a real target."""
    book = make_book(title="Dune", page_count=412)
    svc, _ = _service_with(book)
    user = uuid.uuid4()

    result = await svc.log_reading(user, book.id, action="set", pages=0)
    assert result.pages == 0


@pytest.mark.parametrize("action", ["add", "reduce"])
async def test_zero_pages_is_rejected_where_it_would_record_nothing(action):
    book = make_book(title="Dune", page_count=412)
    svc, _ = _service_with(book)

    with pytest.raises(BusinessLogicError, match="greater than zero"):
        await svc.log_reading(uuid.uuid4(), book.id, action=action, pages=0)


async def test_percentage_needs_a_known_page_count():
    book = make_book(title="Mystery", page_count=0)
    svc, _ = _service_with(book)

    with pytest.raises(BusinessLogicError, match="page count for 'Mystery' is unknown"):
        await svc.log_reading(uuid.uuid4(), book.id, percentage=50)


async def test_pages_win_when_both_pages_and_percentage_are_given():
    book = make_book(title="Dune", page_count=412)
    svc, _ = _service_with(book)

    result = await svc.log_reading(uuid.uuid4(), book.id, pages=10, percentage=50)
    assert result.pages == 10


async def test_remove_untracks_the_book():
    book = make_book(title="Dune", page_count=412)
    svc, repo = _service_with(book)
    user = uuid.uuid4()
    await svc.log_reading(user, book.id, pages=40)

    result = await svc.log_reading(user, book.id, action="remove")

    assert result.sessions_removed == 1 and result.progress is None
    assert repo._sessions == []


async def test_unknown_action_is_a_domain_error_not_a_crash():
    book = make_book(title="Dune", page_count=412)
    svc, _ = _service_with(book)

    with pytest.raises(BusinessLogicError, match="Unknown action"):
        await svc.log_reading(uuid.uuid4(), book.id, action="teleport", pages=5)


async def test_start_tracking_an_already_tracked_book_with_pages_logs_them():
    book = make_book(title="Dune", page_count=412)
    svc, repo = _service_with(book)
    user = uuid.uuid4()
    await svc.start_tracking(user, book.id)

    result = await svc.start_tracking(user, book.id, pages=30)

    assert result.created is False and result.pages_logged == 30
    assert result.progress.pages_read == 30


async def test_undoing_a_tracking_entry_untracks_the_book():
    """A 0-page session *is* the tracking; undoing it leaves nothing behind."""
    book = make_book(title="Dune", page_count=412)
    svc, _ = _service_with(book)
    user = uuid.uuid4()
    await svc.start_tracking(user, book.id)

    result = await svc.undo_last_log(user)

    assert result.session.pages_read == 0 and result.progress is None


async def test_operations_on_an_unknown_book_raise_not_found():
    svc = _make_service()
    with pytest.raises(EntityNotFoundError):
        await svc.log_reading(uuid.uuid4(), uuid.uuid4(), pages=5)


# ---------------------------------------------------------------------------
# Page counts fail with a message a user can act on
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("pages, message", [
    (-5, "The number of pages can't be negative."),
    (100_001, "The number of pages can't be more than 100,000."),
    (2.5, "The number of pages must be a whole number."),
])
async def test_invalid_page_counts_get_a_readable_error(pages, message):
    book = make_book(title="Dune", page_count=412)
    svc, repo = _service_with(book)

    with pytest.raises(BusinessLogicError) as exc:
        await svc.log_reading(uuid.uuid4(), book.id, pages=pages)
    assert exc.value.message == message
    assert repo._sessions == []


@pytest.mark.parametrize("call", ["add_reading_session", "start_tracking"])
async def test_every_write_path_validates_pages(call):
    book = make_book(title="Dune", page_count=412)
    svc, repo = _service_with(book)

    with pytest.raises(BusinessLogicError, match="can't be negative"):
        await getattr(svc, call)(uuid.uuid4(), book.id, -1)
    assert repo._sessions == []


WEDNESDAY = date(2026, 12, 30)


@pytest.mark.parametrize("period, start, end", [
    ("today", date(2026, 12, 30), date(2026, 12, 30)),
    ("yesterday", date(2026, 12, 29), date(2026, 12, 29)),
    ("this_week", date(2026, 12, 28), date(2026, 12, 30)),
    ("last_week", date(2026, 12, 21), date(2026, 12, 27)),
    ("this_month", date(2026, 12, 1), date(2026, 12, 30)),
    ("last_month", date(2026, 11, 1), date(2026, 11, 30)),
    ("this_year", date(2026, 1, 1), date(2026, 12, 30)),
    ("all_time", None, date(2026, 12, 30)),
])
def test_periods_cover_the_right_days(period, start, end):
    assert ReadingService._period_bounds(period, WEDNESDAY) == (start, end)


def test_last_month_in_january_is_december():
    assert ReadingService._period_bounds("last_month", date(2027, 1, 5)) == (
        date(2026, 12, 1),
        date(2026, 12, 31),
    )


def _days_ago(days: int) -> datetime:
    return datetime.now(UTC) - timedelta(days=days)


@pytest.fixture
def library():
    user_id = uuid.uuid4()
    dune = make_book(title="Dune", page_count=400)
    hobbit = make_book(title="The Hobbit", page_count=300)
    repo = FakeReadingRepository(
        page_counts={dune.id: 400, hobbit.id: 300},
        titles={dune.id: "Dune", hobbit.id: "The Hobbit"},
    )
    service = _make_service(repo, FakeBookRepository([dune, hobbit]))
    return service, user_id, dune, hobbit


async def _entries(service, user_id) -> list[tuple]:
    sessions = service.reading_repo._sessions
    owned = [s for s in sessions if s.user_id == user_id]
    return sorted([(s.book_id, s.pages_read, s.session_date.date()) for s in owned], key=str)


@pytest.mark.parametrize(
    "sittings, usual",
    [
        ([20, 20], 20),
        ([18, 22, 47], 20),
        ([2], 5),
        ([150, 30], 30),
        ([90, 20, 20, 30, 30, 30], 30),
    ],
)
async def test_usual_pages_are_what_they_read_in_one_go(library, sittings, usual):
    service, user_id, dune, hobbit = library
    for pages in sittings:
        await service.add_reading_session(user_id, dune.id, pages)
    await service.start_tracking(user_id, hobbit.id)
    await service.add_reading_session(uuid.uuid4(), hobbit.id, 80)

    assert await service.get_usual_pages(user_id) == {dune.id: usual}


async def test_a_long_first_entry_is_not_a_usual_sitting(library):
    service, user_id, dune, _ = library
    await service.log_reading(user_id, dune.id, on_page=250)
    assert await service.get_usual_pages(user_id) == {}


async def test_pages_left_says_where_they_are(library):
    service, user_id, dune, _ = library
    await service.add_reading_session(user_id, dune.id, 100, _days_ago(1))

    result = await service.log_reading(user_id, dune.id, pages_left=40)

    assert (result.action, result.pages, result.progress.pages_read) == ("set", 360, 360)


@pytest.mark.parametrize("pages_left, problem", [
    (500, "'Dune' only has 400 pages in total"),
    (-1, "can't be negative"),
])
async def test_impossible_pages_left_are_a_domain_error(library, pages_left, problem):
    service, user_id, dune, _ = library
    with pytest.raises(BusinessLogicError, match=problem):
        await service.log_reading(user_id, dune.id, pages_left=pages_left)


async def test_a_replacement_keeps_the_day_and_stays_the_last_entry(library):
    service, user_id, dune, hobbit = library
    yesterday = _days_ago(1)
    await service.add_reading_session(user_id, hobbit.id, 10, _days_ago(3))
    await service.add_reading_session(user_id, dune.id, 20, yesterday)

    result = await service.log_reading(user_id, dune.id, action="replace", pages=25)
    undone = await service.undo_last_log(user_id)

    assert (result.action, result.pages) == ("replace", 25)
    assert (undone.session.pages_read, undone.session.session_date.date()) == (25, yesterday.date())


@pytest.mark.parametrize("action", ["add", "set", "replace"])
async def test_a_day_still_to_come_has_no_reading(library, action):
    service, user_id, dune, _ = library
    await service.log_reading(user_id, dune.id, pages=20)
    next_week = date.today() + timedelta(days=7)

    with pytest.raises(BusinessLogicError, match="still to come"):
        await service.log_reading(user_id, dune.id, action=action, pages=30, session_date=next_week)
    assert (await service.get_book_progress(user_id, dune.id)).pages_read == 20


async def test_a_book_added_by_mistake_makes_way_for_the_right_one(library):
    service, user_id, dune, hobbit = library
    await service.start_tracking(user_id, dune.id)

    result = await service.log_reading(user_id, hobbit.id, action="replace")

    assert (result.action, result.pages, result.progress.pages_read) == ("replace", 0, 0)
    assert await service.get_book_progress(user_id, dune.id) is None


async def test_pages_read_are_never_replaced_by_a_book_that_was_only_added(library):
    service, user_id, dune, hobbit = library
    await service.log_reading(user_id, dune.id, pages=20)

    with pytest.raises(BusinessLogicError, match="How many pages"):
        await service.log_reading(user_id, hobbit.id, action="replace")
    assert (await service.get_book_progress(user_id, dune.id)).pages_read == 20


async def test_it_may_already_be_tomorrow_where_they_are(library):
    service, user_id, dune, _ = library
    tomorrow = datetime.now(UTC).date() + timedelta(days=1)
    result = await service.log_reading(user_id, dune.id, pages=20, session_date=tomorrow)
    assert result.progress.pages_read == 20


async def test_a_page_moves_to_the_right_book(library):
    service, user_id, dune, hobbit = library
    await service.add_reading_session(user_id, hobbit.id, 200, _days_ago(3))
    await service.log_reading(user_id, dune.id, on_page=250)

    result = await service.log_reading(user_id, hobbit.id, action="replace", on_page=250)

    assert (result.action, result.progress.pages_read) == ("replace", 250)
    assert await service.get_book_progress(user_id, dune.id) is None


async def test_a_page_moves_to_the_right_book_even_from_one_further_along(library):
    service, user_id, dune, hobbit = library
    for days_ago, pages in ((3, 200), (1, 56)):
        await service.add_reading_session(user_id, hobbit.id, pages, _days_ago(days_ago))
    before = await _entries(service, user_id)
    await service.log_reading(user_id, hobbit.id, action="set", on_page=120)

    result = await service.log_reading(user_id, dune.id, action="replace", on_page=120)

    assert (result.restored.title, result.restored.pages_read) == ("The Hobbit", 256)
    dune_today = (dune.id, 120, _days_ago(0).date())
    assert await _entries(service, user_id) == sorted([*before, dune_today], key=str)


@pytest.mark.parametrize("change", [
    {"action": "reduce", "pages": 12},
    {"action": "set", "on_page": 10},
    {"action": "set", "on_page": 80},
    {"action": "remove"},
])
async def test_undo_puts_back_what_was_taken_off(library, change):
    service, user_id, dune, hobbit = library
    for days_ago, pages in ((4, 30), (2, 40), (1, 10)):
        await service.add_reading_session(user_id, dune.id, pages, _days_ago(days_ago))
    await service.add_reading_session(user_id, hobbit.id, 25)
    before = await _entries(service, user_id)

    await service.log_reading(user_id, dune.id, **change)
    undone = await service.undo_last_log(user_id)

    assert undone.session is None
    assert (undone.book.id, undone.progress.pages_read) == (dune.id, 80)
    assert await _entries(service, user_id) == before


async def test_undo_goes_back_one_change_at_a_time(library):
    service, user_id, dune, _ = library
    totals = [100, 60, 75, 20]
    await service.log_reading(user_id, dune.id, pages=100)
    for change in ({"on_page": 60}, {"pages": 15}, {"on_page": 20}):
        await service.log_reading(user_id, dune.id, **change)

    seen = [(await service.get_book_progress(user_id, dune.id)).pages_read]
    for _ in range(3):
        seen.append((await service.undo_last_log(user_id)).progress.pages_read)
    assert seen == totals[::-1]


async def test_a_refused_correction_leaves_a_book_where_it_was_moved(library):
    service, user_id, dune, hobbit = library
    await service.add_reading_session(user_id, dune.id, 350)
    await service.log_reading(user_id, dune.id, action="set", on_page=310)
    moved = await _entries(service, user_id)

    with pytest.raises(BusinessLogicError, match="only has 300 pages"):
        await service.log_reading(user_id, hobbit.id, action="replace", on_page=310)

    assert await _entries(service, user_id) == moved
    assert (await service.undo_last_log(user_id)).progress.pages_read == 350


@pytest.mark.parametrize("title, pages, left", [("Dune", 20, (42, 90)), ("The Hobbit", 12, (62, 78))])
async def test_correcting_pages_taken_off_takes_off_the_right_ones(library, title, pages, left):
    service, user_id, dune, hobbit = library
    await service.add_reading_session(user_id, dune.id, 62, _days_ago(1))
    await service.add_reading_session(user_id, hobbit.id, 90, _days_ago(1))
    await service.log_reading(user_id, dune.id, action="reduce", pages=12)

    meant = dune if title == "Dune" else hobbit
    result = await service.log_reading(user_id, meant.id, action="replace", pages=pages)

    assert (result.action, result.pages_reduced) == ("reduce", pages)
    assert (result.restored and result.restored.title) == (None if meant is dune else "Dune")
    assert sorted(entry[1] for entry in await _entries(service, user_id)) == sorted(left)


async def test_a_page_after_taking_pages_off_is_where_they_are(library):
    service, user_id, dune, _ = library
    await service.add_reading_session(user_id, dune.id, 62)
    await service.log_reading(user_id, dune.id, action="reduce", pages=12)

    result = await service.log_reading(user_id, dune.id, action="replace", on_page=45)

    assert (result.action, result.progress.pages_read) == ("replace", 45)


@pytest.mark.parametrize("on_page", [None, 0, 40])
async def test_removing_the_wrong_book_is_corrected_in_one_step(library, on_page):
    service, user_id, dune, hobbit = library
    await service.add_reading_session(user_id, dune.id, 62)
    kept = await _entries(service, user_id)
    await service.add_reading_session(user_id, hobbit.id, 40)
    await service.log_reading(user_id, dune.id, action="remove")

    result = await service.log_reading(user_id, hobbit.id, action="replace", on_page=on_page)

    assert (result.action, result.book.title) == ("remove", "The Hobbit")
    assert (result.restored.title, result.restored.pages_read) == ("Dune", 62)
    assert await _entries(service, user_id) == kept


@pytest.mark.parametrize("change", [{"pages": 20}, {"on_page": 60}, {"percentage": 20}, {"pages_left": 240}])
async def test_an_amount_after_a_removal_is_logged_not_removed(library, change):
    service, user_id, dune, hobbit = library
    await service.add_reading_session(user_id, dune.id, 62)
    await service.add_reading_session(user_id, hobbit.id, 40)
    await service.log_reading(user_id, dune.id, action="remove")

    result = await service.log_reading(user_id, hobbit.id, action="replace", **change)

    assert (result.action, result.progress.pages_read) == ("replace", 60)
    assert result.restored.pages_read == 62


async def test_a_removed_book_named_again_is_put_back(library):
    service, user_id, dune, _ = library
    await service.add_reading_session(user_id, dune.id, 62)
    before = await _entries(service, user_id)
    await service.log_reading(user_id, dune.id, action="remove")

    result = await service.log_reading(user_id, dune.id, action="replace")

    assert (result.action, result.pages, result.restored) == ("replace", 62, None)
    assert await _entries(service, user_id) == before


async def test_pages_read_count_even_if_a_page_comes_along(library):
    service, user_id, dune, _ = library
    await service.add_reading_session(user_id, dune.id, 100, _days_ago(1))

    result = await service.log_reading(user_id, dune.id, pages=20, on_page=20)

    assert (result.action, result.progress.pages_read) == ("add", 120)


async def test_a_percentage_replaces_how_far_they_are(library):
    service, user_id, dune, hobbit = library
    await service.add_reading_session(user_id, hobbit.id, 200, _days_ago(3))
    await service.log_reading(user_id, dune.id, action="set", percentage=100)

    result = await service.log_reading(user_id, hobbit.id, action="replace", percentage=100)

    assert result.progress.pages_read == 300
    assert await service.get_book_progress(user_id, dune.id) is None


async def test_a_failed_replacement_can_still_be_undone(library):
    service, user_id, dune, hobbit = library
    await service.add_reading_session(user_id, hobbit.id, 10, _days_ago(3))
    await service.add_reading_session(user_id, dune.id, 20, _days_ago(1))

    with pytest.raises(BusinessLogicError):
        await service.log_reading(user_id, dune.id, action="replace")
    undone = await service.undo_last_log(user_id)

    assert (undone.session.book_id, undone.session.pages_read) == (dune.id, 20)


async def test_replacing_needs_an_entry_to_replace(library):
    service, user_id, dune, _ = library
    with pytest.raises(EntityNotFoundError, match="nothing to undo"):
        await service.log_reading(user_id, dune.id, action="replace", pages=5)


async def test_stats_add_up_pages_days_and_books(library):
    service, user_id, dune, hobbit = library
    await service.add_reading_session(user_id, dune.id, 30, _days_ago(0))
    await service.add_reading_session(user_id, hobbit.id, 50, _days_ago(0))
    await service.add_reading_session(user_id, dune.id, 40, _days_ago(3))
    await service.add_reading_session(user_id, dune.id, 0, _days_ago(9))

    stats = await service.get_stats(user_id, "all_time")

    assert stats.pages == 120
    assert stats.days_read == 2
    assert stats.pages_per_day == 30
    assert [(b.title, b.pages) for b in stats.books] == [("Dune", 70), ("The Hobbit", 50)]
    assert stats.progress is stats.forecast is None


async def test_stats_leave_out_other_days_and_other_users(library):
    service, user_id, dune, _ = library
    await service.add_reading_session(user_id, dune.id, 30, _days_ago(0))
    await service.add_reading_session(user_id, dune.id, 40, _days_ago(1))
    await service.add_reading_session(uuid.uuid4(), dune.id, 99, _days_ago(0))

    assert (await service.get_stats(user_id, "today")).pages == 30


async def test_stats_with_nothing_read_are_zero(library):
    service, user_id, _, _ = library
    stats = await service.get_stats(user_id, "all_time")
    assert (stats.pages, stats.days_read, stats.pages_per_day, stats.books) == (0, 0, 0, [])


async def test_an_unknown_period_is_a_domain_error(library):
    service, user_id, _, _ = library
    with pytest.raises(BusinessLogicError, match="Unknown period 'fortnight'"):
        await service.get_stats(user_id, "fortnight")


async def test_a_forecast_uses_the_recent_pace(library):
    service, user_id, dune, _ = library
    await service.add_reading_session(user_id, dune.id, 100, _days_ago(60))
    await service.add_reading_session(user_id, dune.id, 40, _days_ago(3))
    await service.add_reading_session(user_id, dune.id, 40, _days_ago(0))

    stats = await service.get_stats(user_id, "today", dune.id)

    assert stats.pages == 40
    assert stats.forecast.pages_left == 220
    assert stats.forecast.pages_per_day == 20
    assert stats.forecast.finish_on == datetime.now(UTC).date() + timedelta(days=11)


async def test_a_forecast_can_use_a_pace_they_suggest(library):
    service, user_id, dune, _ = library
    await service.add_reading_session(user_id, dune.id, 100, _days_ago(60))

    forecast = (await service.get_stats(user_id, book_id=dune.id, pages_per_day=30)).forecast

    assert (forecast.pages_left, forecast.pages_per_day, forecast.days) == (300, 30, 10)
    assert forecast.finish_on == datetime.now(UTC).date() + timedelta(days=9)


@pytest.mark.parametrize("pages, days_ago, days_until_done", [(0, 0, 0), (40, 1, 0), (40, 0, 1)])
async def test_today_counts_unless_they_have_read_already(library, pages, days_ago, days_until_done):
    service, user_id, dune, _ = library
    if pages:
        await service.add_reading_session(user_id, dune.id, pages, _days_ago(days_ago))
    else:
        await service.start_tracking(user_id, dune.id)

    forecast = (await service.get_stats(user_id, book_id=dune.id, pages_per_day=400)).forecast

    assert forecast.days == 1
    assert forecast.finish_on == datetime.now(UTC).date() + timedelta(days=days_until_done)


@pytest.mark.parametrize("days, pages_per_day", [(7, 43), (1, 300), (0, 300)])
async def test_a_deadline_gives_the_pace_it_needs(library, days, pages_per_day):
    service, user_id, dune, _ = library
    await service.add_reading_session(user_id, dune.id, 100, _days_ago(60))
    deadline = datetime.now(UTC).date() + timedelta(days=days)

    forecast = (await service.get_stats(user_id, book_id=dune.id, finish_by=deadline)).forecast

    assert (forecast.pages_per_day, forecast.finish_on) == (pages_per_day, deadline)


@pytest.mark.parametrize("question, problem", [
    ({"finish_by": date(2020, 1, 1)}, "can't be in the past"),
    ({"pages_per_day": -5}, "can't be negative"),
    ({"pages_per_day": "thirty"}, "whole number"),
])
async def test_an_impossible_pace_or_deadline_is_a_domain_error(library, question, problem):
    service, user_id, dune, _ = library
    await service.add_reading_session(user_id, dune.id, 100, _days_ago(0))
    with pytest.raises(BusinessLogicError, match=problem):
        await service.get_stats(user_id, book_id=dune.id, **question)


@pytest.mark.parametrize("pages, days_ago", [(400, 0), (50, 40)])
async def test_no_forecast_for_a_finished_or_abandoned_book(library, pages, days_ago):
    service, user_id, dune, _ = library
    await service.add_reading_session(user_id, dune.id, pages, _days_ago(days_ago))
    assert (await service.get_stats(user_id, "all_time", dune.id)).forecast is None

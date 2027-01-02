
import uuid

import pytest

from app.core.exceptions import (
    BookResolutionError,
    EntityNotFoundError,
    ExternalServiceError,
)
from app.schemas.models import NormalizedQuery
from app.services.book_service import DEFAULT_PAGE_COUNT, BookService
from tests.conftest import FakeBookRepository, FakeSearchClient, make_book


class _Librarian:
    def __init__(self, title=None, author=None, is_book=True, picks=0):
        self.named = title and NormalizedQuery(title=title, author=author, is_valid_book_query=is_book)
        self.picks = picks
        self.asked = []

    async def normalize_query(self, raw_query):
        self.asked.append(f"name {raw_query}")
        return self.named

    async def select_best_match(self, raw_query, results):
        self.asked.append(f"select {raw_query}")
        return results[self.picks] if 0 <= self.picks < len(results) else None


def _make_service(repo=None, search=None, librarian=None):
    return BookService(
        repo=repo or FakeBookRepository(),
        search_client=search or FakeSearchClient(),
        intelligence=librarian or _Librarian(),
    )


KALAM = make_book(title="Wings of Fire", authors=["A. P. J. Abdul Kalam"], google_books_id="kalam")
DRAGONS = make_book(title="Wings of Fire", authors=["Tui T. Sutherland"], google_books_id="dragons")
HOBBIT = make_book(title="The Hobbit", authors=["J. R. R. Tolkien"], google_books_id="hobbit")
IT = make_book(title="It", authors=["Stephen King"], google_books_id="it")


# ---------------------------------------------------------------------------
# resolve_book() — from a title to one exact book
# ---------------------------------------------------------------------------

async def test_a_known_author_needs_one_search_and_no_llm():
    librarian, search = _Librarian(), FakeSearchClient([DRAGONS, KALAM])
    service = _make_service(search=search, librarian=librarian)

    result = await service.resolve_book("Wings of Fire", "A.P.J. Abdul Kalam")

    assert result.google_books_id == "kalam"
    assert search.queries == ["Wings of Fire A.P.J. Abdul Kalam"] and not librarian.asked


async def test_a_title_inside_another_title_is_not_that_book():
    service = _make_service(search=FakeSearchClient([HOBBIT, IT]))

    assert (await service.resolve_book("It", "Stephen King")).google_books_id == "it"


async def test_without_an_author_the_llm_says_who_wrote_it():
    librarian, search = _Librarian("Dune", "Frank Herbert"), FakeSearchClient([make_book(title="Dune")])
    result = await _make_service(search=search, librarian=librarian).resolve_book("doon")

    assert result.title == "Dune"
    assert (librarian.asked, search.queries) == (["name doon"], ["Dune Frank Herbert"])


async def test_something_that_is_not_a_book_is_never_searched_for():
    search = FakeSearchClient([HOBBIT])
    service = _make_service(search=search, librarian=_Librarian("hello", is_book=False))

    assert await service.resolve_book("hello") is None
    assert not search.queries


async def test_a_book_the_first_search_misses_gets_a_narrower_one():
    becoming = make_book(title="Becoming", authors=["Michelle Obama"], google_books_id="becoming")
    summary = make_book(title="Summary of Becoming", authors=["Read"], google_books_id="summary")

    class Search(FakeSearchClient):
        async def search_books(self, query, search_by=None, author=None, max_results=10):
            await super().search_books(query, search_by, author)
            return [becoming] if author else [summary]

    librarian, search = _Librarian(), Search()
    result = await _make_service(search=search, librarian=librarian).resolve_book("Becoming", "Michelle Obama")

    assert result.google_books_id == "becoming"
    assert search.queries == ["Becoming Michelle Obama", "Becoming by Michelle Obama"]
    assert not librarian.asked


def _found(name, title, pages, author="Leo Tolstoy"):
    return make_book(title=title, authors=[author], google_books_id=name, page_count=pages)


WAR_AND_PEACE = [
    _found("spam", "War and Peace By Leo Tolstoy", 2407),
    _found("booklet", "War and Peace", 44),
    _found("novel", "War and Peace", 1526, author="graf Leo Tolstoy"),
    _found("about", "Tolstoy's War and Peace", 200, author="R. F. Christian"),
]


@pytest.mark.parametrize("search_by", [None, "title"])
async def test_searching_for_one_book_finds_its_best_edition(search_by):
    service = _make_service(search=FakeSearchClient(WAR_AND_PEACE))

    found = await service.search("War and Peace", search_by, author="Leo Tolstoy")

    assert [book.google_books_id for book in found] == ["novel"]


@pytest.mark.parametrize("search", [
    {"query": "War and Peace"},
    {"query": "Leo Tolstoy", "search_by": "author", "author": "Leo Tolstoy"},
    {"query": "Resurrection", "author": "Leo Tolstoy"},
])
async def test_any_other_search_lists_what_it_finds(search):
    service = _make_service(search=FakeSearchClient(WAR_AND_PEACE))
    assert len(await service.search(**search)) == len(WAR_AND_PEACE)


async def test_the_llm_chooses_when_no_result_has_the_title():
    godaan = make_book(title="Munshi Premchand's Godaan", authors=["Premacanda"], google_books_id="godaan")
    librarian = _Librarian(picks=1)
    service = _make_service(search=FakeSearchClient([HOBBIT, godaan]), librarian=librarian)

    result = await service.resolve_book("Godaan", "Munshi Premchand")

    assert result.google_books_id == "godaan"
    assert librarian.asked == ["select Godaan by Munshi Premchand"]


@pytest.mark.parametrize("results", [[], [HOBBIT]])
async def test_nothing_that_fits_means_no_book(results):
    service = _make_service(search=FakeSearchClient(results), librarian=_Librarian(picks=-1))
    assert await service.resolve_book("xyzzy", "Nobody") is None


async def test_a_book_is_stored_once():
    repo = FakeBookRepository()
    service = _make_service(repo=repo, search=FakeSearchClient([HOBBIT]))

    first, again = [await service.resolve_book("The Hobbit", "Tolkien") for _ in range(2)]

    assert first.id == again.id and len(repo._books) == 1


async def test_a_book_without_a_length_is_stored_with_a_likely_one():
    search = FakeSearchClient([make_book(title="Dune", page_count=0)])
    result = await _make_service(search=search).resolve_book("Dune", "Frank Herbert")

    assert result.page_count == DEFAULT_PAGE_COUNT


class _NoGoogle(FakeSearchClient):
    async def search_books(self, *args, **kwargs):
        raise ExternalServiceError("Google Books", "Request timed out")


async def test_stored_books_still_work_while_google_does_not():
    service = _make_service(repo=FakeBookRepository([DRAGONS, KALAM]), search=_NoGoogle())

    assert (await service.resolve_book("Wings of Fire", "Abdul Kalam")).google_books_id == "kalam"
    with pytest.raises(ExternalServiceError):
        await service.resolve_book("The Hobbit", "J. R. R. Tolkien")


# ---------------------------------------------------------------------------
# Resolving against results the user was just shown
#
# Regression cover for the edition-mismatch bug: searching "ayn rand" showed
# The Fountainhead at 740 pages, but then typing "The Fountainhead" looked it up
# again and tracked a 754-page volume.
# ---------------------------------------------------------------------------

def _as_shown(book):
    """A book payload as execute_search_books stores it in session metadata."""
    data = book.model_dump(mode="json")
    data.pop("description", None)
    return data


FOUNTAINHEAD = make_book(
    title="The Fountainhead", authors=["Ayn Rand"], google_books_id="vol_740", page_count=740
)


@pytest.mark.parametrize("title", ["The Fountainhead", "fountainhead"])
async def test_a_book_they_were_just_shown_is_that_edition(title):
    other = make_book(title="The Fountainhead", google_books_id="vol_754", page_count=754)
    search, repo = FakeSearchClient([other]), FakeBookRepository()
    service = _make_service(repo=repo, search=search)

    result = await service.resolve_book(title, "Ayn Rand", [_as_shown(FOUNTAINHEAD)])
    again = await service.resolve_book(title, "Ayn Rand", [_as_shown(FOUNTAINHEAD)])

    assert (result.google_books_id, result.page_count) == ("vol_740", 740)
    assert again.id == result.id and len(repo._books) == 1
    assert not search.queries


@pytest.mark.parametrize("shown", [
    make_book(title="Letters of Ayn Rand", google_books_id="letters"),
    make_book(title="Dune Messiah", google_books_id="messiah"),
    make_book(title="Dune", authors=["Kevin J. Anderson"], google_books_id="comic"),
])
async def test_another_book_on_screen_is_not_the_one_they_named(shown):
    search = FakeSearchClient([make_book(title="Dune", google_books_id="vol_dune")])
    result = await _make_service(search=search).resolve_book("Dune", "Frank Herbert", [_as_shown(shown)])

    assert result.google_books_id == "vol_dune"


async def test_a_shown_book_with_too_little_data_is_looked_up():
    search = FakeSearchClient([make_book(title="Dune", google_books_id="vol_dune")])
    shown = [{"google_books_id": "vol_never_seen", "title": "Dune"}]

    result = await _make_service(search=search).resolve_book("Dune", "Frank Herbert", shown)

    assert result.google_books_id == "vol_dune"


# ---------------------------------------------------------------------------
# resolve() — the single entry point both adapters use
# ---------------------------------------------------------------------------

async def test_resolve_prefers_an_explicit_volume_id_over_the_title():
    """The id is the stronger reference: it names one edition exactly."""
    wanted = make_book(title="The Fountainhead", google_books_id="vol_740", page_count=740)
    other = make_book(title="The Fountainhead", google_books_id="vol_754", page_count=754)
    search = FakeSearchClient(results=[other, wanted])

    service = _make_service(search=search)
    result = await service.resolve("The Fountainhead", volume_id="vol_740")

    assert result.google_books_id == "vol_740"
    assert search.last_query is None  # no title search happened


READER = uuid.uuid4()


@pytest.mark.parametrize("title", ["The Hobbit", "the hobbit"])
async def test_a_title_the_reader_tracks_means_their_edition(title):
    found = make_book(title="The Hobbit", google_books_id="vol_292", page_count=292)
    tracked = make_book(title="The Hobbit", google_books_id="vol_329", page_count=329)
    repo = FakeBookRepository([tracked])
    repo.tracked = {READER: [tracked]}
    service = _make_service(repo=repo, search=FakeSearchClient([found]))

    assert await service.resolve(title, reader_id=READER) is tracked
    assert (await service.resolve(title, reader_id=uuid.uuid4())).id == found.id
    assert (await service.resolve(title, volume_id="vol_292", reader_id=READER)).id == found.id


async def test_tracking_a_sequel_does_not_capture_the_first_book():
    first, sequel = make_book(title="Dune"), make_book(title="Dune Messiah", google_books_id="vol_2")
    repo = FakeBookRepository([sequel])
    repo.tracked = {READER: [sequel]}
    service = _make_service(repo=repo, search=FakeSearchClient([first]))

    assert (await service.resolve("Dune", reader_id=READER)).id == first.id


async def test_a_book_they_track_is_not_its_namesake():
    repo = FakeBookRepository([DRAGONS])
    repo.tracked = {READER: [DRAGONS]}
    service = _make_service(repo=repo, search=FakeSearchClient([DRAGONS, KALAM]))

    theirs = await service.resolve("Wings of Fire", reader_id=READER)
    other = await service.resolve("Wings of Fire", author="Abdul Kalam", reader_id=READER)

    assert (theirs.google_books_id, other.google_books_id) == ("dragons", "kalam")


async def test_a_book_picked_from_a_list_keeps_the_page_count_it_was_shown_with():
    shown = make_book(title="Hyperion", google_books_id="vol_1", page_count=532)
    fetched = make_book(title="Hyperion", google_books_id="vol_1", page_count=496)
    service = _make_service(search=FakeSearchClient(results=[fetched]))

    result = await service.resolve("Hyperion", volume_id="vol_1", recent_results=[_as_shown(shown)])

    assert result.page_count == 532


async def test_resolve_by_volume_id_stores_a_fetched_volume_once():
    wanted = make_book(title="Anthem", google_books_id="vol_anthem")
    repo = FakeBookRepository()
    service = _make_service(repo=repo, search=FakeSearchClient(results=[wanted]))

    first = await service.resolve(volume_id="vol_anthem")
    second = await service.resolve(volume_id="vol_anthem")

    assert first.id == second.id and len(repo._books) == 1


async def test_resolve_falls_back_to_the_title_when_the_volume_is_unknown():
    found = make_book(title="Dune", google_books_id="vol_dune")
    service = _make_service(search=FakeSearchClient(results=[found]))

    result = await service.resolve("Dune", volume_id="vol_gone")
    assert result.google_books_id == "vol_dune"


@pytest.mark.parametrize("kwargs", [
    {"title": "xyzzy nonsense"},
    {"volume_id": "vol_gone"},
    {},
])
async def test_resolve_raises_a_not_found_when_nothing_matches(kwargs):
    service = _make_service(search=FakeSearchClient(results=[]))
    with pytest.raises(BookResolutionError) as exc:
        await service.resolve(**kwargs)
    assert isinstance(exc.value, EntityNotFoundError)  # so REST maps it to 404


async def test_search_rejects_a_blank_query_before_calling_the_client():
    search = FakeSearchClient(results=[make_book()])
    with pytest.raises(Exception, match="Give something to search for"):
        await _make_service(search=search).search("   ")
    assert search.last_query is None

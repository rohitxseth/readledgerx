import asyncio
import logging
import os
import re
import sys
from collections import Counter
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from statistics import median
from time import perf_counter
from uuid import uuid4

from langchain_core.callbacks import get_usage_metadata_callback
from sqlalchemy import delete, select

from app.chat import router_agent, ui
from app.chat.chat_service import process_message
from app.chat.suggestions import Chip, Suggestions, is_fixed
from app.core import dependencies
from app.database import async_engine
from app.models import books, reading_sessions, users
from app.repositories.book_repository import BookRepository
from app.repositories.reading_repository import ReadingRepository
from app.repositories.user_repository import UserRepository
from app.schemas.chat import ChatRequest
from evals.cases import CASES, LIBRARY, TODAY, Case, Click, Tap
from evals.catalogue import BOOKS, Catalogue

_CONCURRENT = 6
_calls: ContextVar[list[str]] = ContextVar("calls")
_execute_tool = router_agent.execute_tool


@dataclass
class Outcome:
    case: Case
    replies: list[dict] = field(default_factory=list)
    transcript: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    seconds: list[float] = field(default_factory=list)
    first_seen: list[float] = field(default_factory=list)
    typed: list[bool] = field(default_factory=list)
    showed_cards: list[bool] = field(default_factory=list)
    rewritten: int = 0
    tokens: Counter = field(default_factory=Counter)


async def _record(name: str, args: dict, context: dict) -> dict:
    _calls.get().append(f"{name}{args}")
    return await _execute_tool(name, args, context)


async def _stock_the_catalogue() -> None:
    async with async_engine.begin() as conn:
        if await conn.scalar(select(books.c.id).limit(1)):
            sys.exit("Evals need an empty database. Point DATABASE_URL at one.")
        for book in BOOKS.values():
            await BookRepository(conn).create(book)


async def _new_reader(case: Case):
    async with async_engine.begin() as conn:
        user = await UserRepository(conn).create(f"{uuid4().hex}@evals", None)
    if not case.empty:
        for title, sessions in LIBRARY.items():
            for days_ago, pages in sessions.items():
                async with async_engine.begin() as conn:
                    book = await BookRepository(conn).get_by_google_volume_id(
                        BOOKS[title].google_books_id
                    )
                    await ReadingRepository(conn).create_session(
                        user.id,
                        book.id,
                        pages,
                        datetime.now(UTC) - timedelta(days=days_ago),
                    )
    return user


def _visible(reply: dict) -> str:
    lines = []
    for element in reply["response"]["elements"]:
        if element["type"] == "text":
            lines.append(element["content"])
        elif element["type"] == "book_progress":
            data = element["data"]
            lines.append(
                f"[card] {data['title']} {data['pages_read']}/{data['total_pages']}"
            )
        elif element["type"] == "book_list":
            for book in element["books"]:
                read = f" {book['pages_read']}" if "pages_read" in book else ""
                lines.append(f"[book] {book['title']}{read}")
        else:
            lines.append(f"[{element['type']}]")
    return "\n".join(lines)


async def _records(user_id) -> tuple[dict[str, int], list[tuple]]:
    async with async_engine.connect() as conn:
        progress = await ReadingRepository(conn).get_all_progress(user_id)
        sessions = await conn.execute(
            select(books.c.title, reading_sessions.c.pages, reading_sessions.c.read_on)
            .select_from(
                reading_sessions.join(books, reading_sessions.c.book_id == books.c.id)
            )
            .where(reading_sessions.c.user_id == user_id)
        )
        return {p.title: p.pages_read for p in progress}, [tuple(s) for s in sessions]


def _new_titles(reply: dict) -> list[str]:
    return [
        book["title"]
        for element in reply["response"]["elements"]
        if element["type"] == "book_list"
        for book in element["books"]
        if "pages_read" not in book
    ]


def _problems(outcome: Outcome, pages: dict, sessions: list) -> list[str]:
    case, reply = outcome.case, outcome.replies[-1]
    start = {} if case.empty else {t: sum(s.values()) for t, s in LIBRARY.items()}
    expected = {t: n for t, n in {**start, **case.pages}.items() if n is not None}
    problems = []

    if case.picks:
        shown = _new_titles(outcome.replies[0])
        if len(shown) < abs(case.picks):
            return [f"only showed {shown}"]
        expected[shown[case.picks - (case.picks > 0)]] = 0
    if pages != expected:
        problems.append(f"expected {expected}, got {pages}")
    if case.session:
        title, count, days_ago = case.session
        if (title, count, TODAY - timedelta(days=days_ago)) not in sessions:
            problems.append(f"nothing saved for {days_ago} days ago")

    visible = _visible(reply)
    problems += [f"doesn't say {p}" for p in case.says if not re.search(p, visible)]
    problems += [f"says {p}" for p in case.never_says if re.search(p, visible)]

    suggested = [title for title in _new_titles(reply) if title not in start]
    if case.suggests and len(suggested) != case.suggests:
        problems.append(f"suggested {suggested}")
    if case.cards is not None and outcome.showed_cards[-1] != case.cards:
        problems.append("shows no cards" if case.cards else "shows cards")
    return problems


async def _opening_chips(user) -> list[Chip]:
    async with async_engine.connect() as conn:
        service = dependencies.get_reading_service(conn)
        return (await Suggestions.for_reader(user.id, service)).opening()


def _labels(chips: list[Chip]) -> list[str]:
    return [chip if isinstance(chip, str) else chip["label"] for chip in chips]


def _request(turn: str | Click | Tap, chips: list[Chip]) -> dict:
    if isinstance(turn, Tap) and turn.label:
        turn = dict(zip(_labels(chips), chips, strict=True))[turn.label]
    elif isinstance(turn, Tap):
        turn = next(chip for chip in chips if not is_fixed(chip))
    elif isinstance(turn, Click):
        turn = asdict(turn)
    if isinstance(turn, str):
        return {"message": turn}
    action = {"action": turn["action"], "payload": turn["payload"]}
    return {"message": turn["label"], "action_data": action}


async def _talk(outcome: Outcome, user) -> None:
    session_id = None
    chips = await _opening_chips(user)
    for turn in outcome.case.turns:
        _calls.get().clear()
        request = ChatRequest(session_id=session_id, **_request(turn, chips))

        seen, typed = [], []

        async def receive(frame, seen=seen, typed=typed):
            if frame["type"] == "text_chunk":
                typed.append(frame["content"])
            if frame["type"] == "text_restart":
                outcome.transcript.append(f"    [taken back] {''.join(typed)}")
                outcome.rewritten += 1
                typed.clear()
            if frame.get("element", {}).get("type") != "progress":
                seen.append(perf_counter())

        started = perf_counter()
        async with async_engine.begin() as conn:
            reply = await process_message(request, user, conn, receive)
        seen.append(perf_counter())
        outcome.seconds.append(seen[-1] - started)
        outcome.first_seen.append(seen[0] - started)
        said = ui.spoken(reply["response"]["elements"])
        outcome.typed.append("".join(typed) == said)
        outcome.showed_cards.append(bool(ui.on_screen(reply["response"]["elements"])))

        session_id, chips = reply["session_id"], reply["suggestions"]
        outcome.replies.append(reply)
        sent = request.said if isinstance(turn, str) else f"[tap] {request.said}"
        outcome.transcript += [f"  > {sent}", *(f"    {call}" for call in _calls.get())]
        outcome.transcript += [f"  {line}" for line in _visible(reply).splitlines()]
        outcome.transcript.append(f"    [chips] {' | '.join(_labels(chips))}")


async def _run(case: Case, turnstile: asyncio.Semaphore) -> Outcome:
    outcome = Outcome(case)
    async with turnstile:
        _calls.set([])
        user = await _new_reader(case)
        try:
            with get_usage_metadata_callback() as usage:
                await _talk(outcome, user)
            for used in usage.usage_metadata.values():
                cached = used.get("input_token_details", {}).get("cache_read", 0)
                outcome.tokens["read"] += used["input_tokens"]
                outcome.tokens["cached"] += cached
                outcome.tokens["written"] += used["output_tokens"]
            outcome.problems = _problems(outcome, *await _records(user.id))
        except Exception as error:
            outcome.problems = [f"failed: {error!r}"]
        async with async_engine.begin() as conn:
            await conn.execute(delete(users).where(users.c.id == user.id))
    return outcome


def _report(outcomes: list[Outcome]) -> str:
    passed, total, tokens = Counter(), Counter(), Counter()
    for outcome in outcomes:
        total[outcome.case.group] += 1
        passed[outcome.case.group] += not outcome.problems
        tokens += outcome.tokens

    def every(name: str, group: str | None = None) -> list:
        return [
            value
            for outcome in outcomes
            if group in (None, outcome.case.group)
            for value in getattr(outcome, name)
        ]

    seconds = every("seconds")
    each = {name: round(tokens[name] / len(seconds)) for name in tokens}
    return "\n".join(
        [
            "| Conversations | Passed | First seen | Complete |",
            "|---|---|---|---|",
            *(
                f"| {group} | {passed[group]}/{total[group]} "
                f"| {median(every('first_seen', group)):.1f} s "
                f"| {median(every('seconds', group)):.1f} s |"
                for group in total
            ),
            f"| **All** | **{passed.total()}/{total.total()}** "
            f"| **{median(every('first_seen')):.1f} s** | **{median(seconds):.1f} s** |",
            "",
            f"Per message: {each.get('read', 0)} tokens read "
            f"({each.get('cached', 0)} cached), {each.get('written', 0)} written.",
            f"Replies typed live: {sum(every('typed')) / len(seconds):.0%}. "
            f"With cards: {sum(every('showed_cards')) / len(seconds):.0%}. "
            f"Rewritten after typing: {sum(o.rewritten for o in outcomes)}.",
        ]
    )


async def main() -> None:
    logging.getLogger("httpx").setLevel(logging.WARNING)
    router_agent.execute_tool = _record
    dependencies.GoogleBooksClient = Catalogue
    wanted = sys.argv[1:]
    cases = [case for case in CASES if not wanted or case.group in wanted]

    await _stock_the_catalogue()
    turnstile = asyncio.Semaphore(_CONCURRENT)
    try:
        outcomes = await asyncio.gather(*(_run(case, turnstile) for case in cases))
    finally:
        async with async_engine.begin() as conn:
            await conn.execute(delete(books))
        await async_engine.dispose()

    for outcome in outcomes:
        print(f"\n{'FAIL' if outcome.problems else 'pass'}  {outcome.case.group}")
        print("\n".join(outcome.transcript))
        for problem in outcome.problems:
            print(f"  !! {problem}")

    report = _report(outcomes)
    print(f"\n{report}")
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a") as file:
            file.write(f"{report}\n\n")


if __name__ == "__main__":
    asyncio.run(main())

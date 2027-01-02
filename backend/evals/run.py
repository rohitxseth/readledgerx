import asyncio, logging
from collections import Counter, defaultdict
from app.chat import router_agent
from app.core import dependencies
from app.database import async_engine
from app.models import books
from sqlalchemy import delete
from evals import base
from evals.catalogue import Catalogue
total = Counter()
async def groups(names, times):
    router_agent.execute_tool = base._record
    chosen = [case for case in base.CASES if str(case.turns) in names]
    gate = asyncio.Semaphore(6)
    outcomes = await asyncio.gather(*(base._run(case, gate) for case in chosen for _i in range(times)))
    score, count, bad = Counter(), Counter(), defaultdict(list)
    for o in outcomes:
        count[o.case.group] += 1; score[o.case.group] += not o.problems; total.update(o.tokens)
        if o.problems: bad[str(o.case.turns)[:120]].append(o)
    print("CASES " + ", ".join(f"{g} {score[g]}/{count[g]}" for g in count) + f" | all {score.total()}/{count.total()}")
    for turns, failed in bad.items():
        print(f"MISS {len(failed)}/{times} {turns} -> {'; '.join(failed[0].problems)[:200]}")
        print("\n".join("      " + line[:330] for line in failed[0].transcript if "[chips]" not in line))

NAMES = [str(t) for t in (["my book club is reading Sapiens next month"], ["books about stoicism", "track the second one"], ["I logged Dune by mistake, delete that entry"], ["remove Atomic Habits from my list", "oops, I meant Dune"], ["I'm on page 120 of Dune", "sorry, that was Sapiens"], ["undo my last log"], ["I read 20 pages of Dune", "no, I read 20 pages of The Hobbit"], ["finished Dune", "oops no, I meant The Hobbit"], ["take 12 pages off Dune, I logged too much", "oops, I meant The Hobbit"], ["I read 20 pages of Dune", "undo that", "I meant The Hobbit"], ["I read 5000 pages of Dune", "sorry, 50"])]
async def main():
    logging.getLogger("httpx").setLevel(logging.WARNING); dependencies.GoogleBooksClient = Catalogue
    await base._stock_the_catalogue()
    try: await groups(NAMES, 10)
    finally:
        async with async_engine.begin() as conn: await conn.execute(delete(books))
        await async_engine.dispose()
    print("| Conversations |")
asyncio.run(main())

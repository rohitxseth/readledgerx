# ReadLedger

[![CI](https://github.com/rohitxseth/readledgerx/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/rohitxseth/readledgerx/actions/workflows/ci.yml)

**[Try it live at readledger.in](https://readledger.in)**: click "Try the demo", no sign-up needed.

A reading tracker you talk to. An LLM works out what you mean and writes the reply. Tested Python services do the saving and the counting.

FastAPI · LangChain · OpenAI · PostgreSQL · React · WebSockets · Docker

![ReadLedger demo](docs/demo.gif)

## What it does

- Logs reading from plain sentences: *"read 40 pages of Dune"*, *"I'm at 25% of Sapiens"*, *"actually make that 30"*, *"undo that"*.
- Answers questions about it: *"how many pages did I read this week?"*, *"when will I finish Dune at 30 pages a day?"*.
- Suggests what to read next: *"something like Dune, but shorter"*.
- Talks about books and searches for them: *"is Dune worth sticking with?"*, *"books by Ayn Rand"*.
- Types its replies live, and shows cards only when there is something to look at or choose from.
- Replies in the language you write in: *"maine aaj Dune ke 15 pages padhe"*, *"leí 20 páginas de Dune"*.
- Suggests what you may want to say next, from the conversation and your own reading: *"Is it hard to get into?"*, *"I read 20 pages of Dune"*, *"Undo that"*.
- Offers the same operations as a REST API, documented at `/docs`.

## How it works

```mermaid
flowchart LR
    Chat["Chat over a WebSocket<br/>agent + 7 tools"] --> S
    REST["REST API"] --> S
    S["Services<br/>BookService, ReadingService"] --> P{{"Protocols"}}
    P -.-> DB["Repositories<br/>PostgreSQL"]
    P -.-> G["Google Books"]
    P -.-> L["LLM for loose titles"]
```

The chat agent and the REST API are two adapters over the same services. The services know nothing about chat, SQL or HTTP. They depend on Protocols, and one module wires in the real implementations.

The model decides what you mean. Python decides what is true:

- **Only your own reading is saved.** Before saving, the model has to state what the message was. Python refuses plans, opinions and other people's reading, so *"my friend read 100 pages of Dune"* changes nothing.
- **Numbers are checked as they are typed.** A number that isn't in the conversation or the data never reaches the screen, unless it's a year, such as when a book came out.
- **Nothing is saved twice.** Each reply is stored with the tool calls behind it, so the model knows what is already done.
- **Corrections are exact.** *"Oops, I meant Atomic Habits"* moves the entry and puts the wrong book back as it was. If the new entry doesn't fit, nothing changes.
- **Suggestions have to exist.** A suggested book is looked up first, and shown only if the title and author match.
- **Loose titles become one exact book.** *"harry potter 1"* becomes a title and an author, and a search result has to match both. Booklets and odd editions with the same title are skipped. The LLM can say which book is meant, but never make one up.
- **Every turn ends.** A message gets at most three LLM calls, and the last one can't use tools.

[DESIGN.md](./DESIGN.md) explains each decision, what it costs and when I would change it.

## Tests and evals

581 backend tests and 56 frontend tests run in CI, with no database, network or LLM. One suite runs every shared operation through both the chat agent and the REST API and checks that the results match.

Those tests use a scripted model, so they can't say whether the agent understands people. The evals can. They run 356 conversations through the real model, against a real database, and compare what was saved, said and shown with the right answer.

| Last run, `gpt-6-luna` | |
|---|---:|
| Conversations handled correctly | 353 of 356 |
| Median time to the first words or card | 0.8 s |
| Median time to a full reply with its suggestions | 1.6 s |
| Replies that type out live | 95% |

That flatters it, because the prompt and the checks were tuned on most of these conversations. On 44 that neither version had seen, the first version of the agent got 60% right and the redesigned one 95%.

```bash
cd backend && uv run pytest
cd frontend && npm install && npm test
```

The evals need an API key and an empty database of their own. A full run takes about three minutes and costs about seven US cents.

```bash
docker compose exec postgres-db createdb -U user evals

cd backend
export DATABASE_URL=postgresql://user:password@localhost:5433/evals
uv run python -m app.init_db
uv run python -m evals.run                  # all of them
uv run python -m evals.run logging talking  # only these groups
```

## Run it

You need Docker, an OpenAI API key and a Google Books API key.

```bash
git clone https://github.com/rohitxseth/readledgerx.git
cd readledgerx
cp backend/.env.example backend/.env    # then fill in JWT_SECRET_KEY and the two API keys
docker compose up --build
```

Open <http://localhost:8000> and log in with any email address. Unless you set `RESEND_API_KEY`, the login code is in the log: `docker compose logs app | grep code`.

This is the container that runs in production. FastAPI serves the API, the WebSocket and the built frontend.

<details>
<summary>Live reload while coding</summary>

You need Python 3.12+, [uv](https://docs.astral.sh/uv/) and Node 24.

```bash
docker compose up -d postgres-db

cd backend
uv sync
uv run python -m app.init_db
uv run uvicorn app.main:app --reload
```

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Then open <http://localhost:5173>.

</details>

## Deployment

`render.yaml` runs the image on Render, with a hosted PostgreSQL such as Neon. Pushing to `deploy-production` deploys once GitHub Actions passes.

- **Secrets:** `DATABASE_URL` (the direct connection, not the pooled one), `OPENAI_API_KEY`, `GOOGLE_BOOKS_API_KEY` and `RESEND_API_KEY`. Resend also needs DNS records for the domain in `EMAIL_FROM`. Render generates `JWT_SECRET_KEY`.
- **Usage caps:** the `DAILY_*` variables and `MONTHLY_REQUESTS_TOTAL` limit what a public instance can spend on messages, sign-ups, demos and login codes. The daily ones reset at midnight UTC (5:30 AM IST), and 0 means unlimited.
- **Demo guests:** each visitor gets a private account for 15 minutes. Starting again in the same browser doesn't reset its message count. Guests older than a day are deleted when the next one starts.
- **Health checks:** `/livez` leaves the database idle. `/health` checks it too.

## Known limitations

- **It can still misread you.** Each reply says what was saved, and *"undo that"* takes back the last change.
- **Only reading is stored.** There are no goals, reminders, ratings or notes, and the agent says so.
- **Dates are in UTC**, so "today" can be a day off for some readers.
- **Book data follows Google Books.** Search returns English books only, and a book with no page count is stored as 500 pages.
- **A page reload starts a new conversation.**
- **Logging out can't cancel a token.** It expires after 7 days, or 15 minutes in the demo.
- **No migrations.** `init_db.sql` only adds what is missing, so changing or dropping a column is a manual step.

## Project structure

```
backend/app/
  chat/           the agent, its prompt and tools, UI elements, chat storage
  routers/        REST routes and the WebSocket
  services/       the rules for books, reading, login and the demo
  interfaces/     Protocols the services depend on
  repositories/   SQL
  integrations/   Google Books and email
  domain/         mappers and title matching
  core/           wiring, errors and usage caps
backend/tests/    in-memory tests
backend/evals/    conversations scored with the real model
frontend/src/     the React client
```

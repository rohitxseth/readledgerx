# ReadLedger

[![CI](https://github.com/rohitxseth/readledgerx/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/rohitxseth/readledgerx/actions/workflows/ci.yml)

**[Try it live at readledger.in](https://readledger.in)**: click "Try the demo", no sign-up needed.

A reading tracker you talk to. An LLM works out what you mean and writes the reply. Tested domain services, shared with a REST API, do the saving and the counting.

![ReadLedger demo](docs/demo.gif)


## What it does

- Logs reading from plain sentences: *"read 40 pages of Dune"*, *"I'm at 25% of Sapiens"*, *"actually make that 30"*, *"undo that"*.
- Resolves loose titles like *"harry potter 1"* to one specific Google Books volume, and stores it in a shared catalogue.
- Answers questions about your reading: *"which book am I closest to finishing?"*, *"how many pages did I read this week?"*, *"when will I finish Dune at 30 pages a day?"*.
- Suggests what to read next from what you've read: *"what should I read next?"*, *"something like Dune, but shorter"*.
- Talks about books and searches by author or title: *"is Dune worth sticking with?"*, *"books by Ayn Rand"*.
- Answers in words, typed out as they are written, and shows cards only when there is something to look at or choose from.
- Streams those replies over a WebSocket as typed UI elements (text, progress cards, book lists) that a React client renders.
- Exposes the same operations as a REST API, documented at `/docs`.

## Quickstart

Prerequisites: Docker with Compose, an Azure OpenAI deployment or an OpenAI API key, and a Google Books API key.

```bash
git clone https://github.com/rohitxseth/readledgerx.git
cd readledgerx
cp backend/.env.example backend/.env
```

Edit `backend/.env`:

| Variable | What to set |
|----------|-------------|
| `JWT_SECRET_KEY` | Required. The backend refuses to start with the placeholder or with anything shorter than 32 characters. Generate one: `python3 -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_DEPLOYMENT` | Your Azure OpenAI values. To use OpenAI instead, delete these three lines, then uncomment `OPENAI_API_KEY` and set it (it must start with `sk-`). The placeholders are non-empty, so leaving them in selects Azure. |
| `GOOGLE_BOOKS_API_KEY` | A key from a Google Cloud project with the Books API enabled. Google rejects the placeholder value, and keyless requests share a public daily quota that runs out, so search is unreliable without a key. |
| `RESEND_API_KEY` | Optional. Without it, login codes are printed in the backend's log instead of emailed. |

Then start everything:

```bash
docker compose up --build
```

This starts PostgreSQL (the schema in `backend/init_db.sql` is applied on first start), the API on port 8000 and the frontend on port 5173. Open <http://localhost:5173> and log in with any email address. The code to type is in the backend's log: `docker compose logs readledger-backend | grep code`.

- Health check: `curl localhost:8000/health` returns `{"status":"healthy","database":"connected"}`
- REST API docs: <http://localhost:8000/docs>

<details>
<summary>Run the backend and frontend on the host instead</summary>

Requires Python 3.12+, [uv](https://docs.astral.sh/uv/) and Node 18+. The default `DATABASE_URL` in `.env.example` already points at the Compose database on `localhost:5433`.

```bash
docker compose up -d postgres-db

cd backend
uv sync
uv run uvicorn app.main:app --reload --port 8000
```

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

</details>

## Architecture

The chat agent is a routing layer over domain services that know nothing about chat. `BookService` and `ReadingService` hold the rules for books and reading, and import nothing chat-related, SQL or HTTP. The REST routers and the chat agent are two adapters over them: each parses its input, calls a service and renders the result.

The LLM is used in two places only: the chat agent, which picks operations and writes the reply, and two stages of book resolution that run after plain string matching has failed.

### Layers and the composition root

```mermaid
flowchart TD
    subgraph Adapters
        REST["REST routers<br/>routers/books.py, routers/reading.py"]
        Chat["Chat adapter<br/>ws_chat → chat_service → RouterAgent → tools"]
    end
    subgraph Services["Domain services"]
        BS["BookService<br/>search · find · resolve"]
        RS["ReadingService<br/>start_tracking · log_reading · undo_last_log<br/>get_all_progress · get_stats"]
    end
    P{{"interfaces/ (typing.Protocol)<br/>IBookRepository · IReadingRepository<br/>IBookSearchClient · IBookIntelligence"}}
    Impl["Implementations<br/>BookRepository, ReadingRepository (SQLAlchemy Core)<br/>GoogleBooksClient (httpx)<br/>BookIntelligenceService (LLM)"]
    DI["core/dependencies.py<br/>composition root"]

    REST --> BS
    REST --> RS
    Chat --> BS
    Chat --> RS
    BS --> P
    RS --> P
    Impl -. satisfies .-> P
    DI -. builds services from .-> Impl
```

- Services type every dependency as a Protocol. `BookService` takes an `IBookRepository`, an `IBookSearchClient` and an `IBookIntelligence`; it never sees a database connection or an LLM client.
- `app/core/dependencies.py` is the one composition root. It is the only module that constructs repositories, the Google Books client, the LLM client, the email client and the token service, and `tests/test_architecture.py` fails if any other module in `app/` does. REST routes receive services through FastAPI `Depends`; the chat adapter calls the same provider functions with the turn's connection.
- Tests replace each Protocol with an in-memory fake, most of them in `tests/conftest.py`. None of the fakes import the interface they satisfy.

The two adapters map onto the same service calls:

| Operation | REST | Chat tool | Service call |
|-----------|------|-----------|--------------|
| Search | `GET /books/search?q=` | `search_books` | `BookService.search` |
| Track a book | `POST /books/track` | `start_tracking` | `BookService.resolve` → `ReadingService.start_tracking` |
| Log pages | `POST /reading/log` | `log_reading` | `BookService.resolve` → `ReadingService.log_reading` |
| Undo last entry | `DELETE /reading/last` | `undo_last_log` | `ReadingService.undo_last_log` |
| Progress | `GET /progress` | `show_progress` | `ReadingService.get_all_progress` |
| Totals, pace and finish dates | `GET /reading/stats` | `reading_stats` | `ReadingService.get_stats` |
| Suggest books | chat only | `recommend_books` | `BookService.find`, once per suggestion |

A rule violation reads the same through both. Logging 500 pages of a 412-page book returns `400` with *"'Dune' only has 412 pages left (0/412 read). Try logging 412 pages instead."* over REST, and that sentence as the chat reply. `tests/test_adapter_equivalence.py` runs every shared operation through both adapters against identical fakes and asserts the same service calls, the same resulting state and the same result or error message.

The API also has `/auth/code` (emails a login code), `/auth/verify` (exchanges it for a token), `/auth/demo` (a guest account with sample books, signed in for 15 minutes), `/chat/sessions`, `/chat/history`, and `POST /chat/message`, which runs one chat turn without streaming. Every API route except `/auth/*` and `/health` requires `Authorization: Bearer <JWT>`; the WebSocket takes the token in its first frame.

### One chat turn

```mermaid
sequenceDiagram
    participant B as Browser
    participant WS as ws_chat
    participant CS as chat_service
    participant RA as RouterAgent
    participant LLM
    participant T as Tools
    participant S as Services
    participant DB as PostgreSQL

    B->>WS: {type:"auth", token}
    WS-->>B: {type:"auth_ok"}
    B->>WS: {type:"message", message:"I read 40 pages of Dune"}
    Note over WS,DB: one transaction for the whole turn
    WS->>CS: process_message
    CS->>DB: load or create chat session, save user message, load history
    CS->>RA: run(user_input, history)
    RA->>LLM: today's date, their books, the conversation, 7 tool schemas
    LLM-->>RA: log_reading{basis:"read_it", book_title:"Dune", pages:40}
    RA-->>B: element: progress ("Updating your reading…")
    RA->>T: execute_tool
    T->>S: BookService.resolve("Dune")
    T->>S: ReadingService.log_reading(add, 40)
    S->>DB: INSERT reading_sessions
    T-->>RA: BDUI elements
    RA-->>B: element: the progress card
    RA->>LLM: the tool's result
    LLM-->>RA: "Logged 40 pages of Dune. You're at page 40 now."
    RA->>RA: is each number in the data?
    RA-->>B: text_chunk: the reply, as it is written
    CS->>DB: save assistant message, its ui_payload and its tool calls
    CS-->>B: {type:"done", response, suggestions}
```

A turn gets at most three LLM calls. The model sees each tool's result before it replies or acts again, so *"log 10 pages of whatever I read most recently"* works, and the last call can't use tools, so every turn ends in a reply. Every reply streams as it is written. "Help" is answered without the LLM.

The model decides what you mean. Python decides what is true:

- **Only your own reading is saved.** To save anything, the model has to state what the message was: reading you did, a correction, a plan or opinion, someone else's reading, or giving up on a book. Python refuses the last three, so *"my friend read 100 pages of Dune"* changes nothing.
- **Cards are for looking at or choosing from.** The model also has to state whether you asked to see your books or asked a question. A question gets words, and cards still on screen from the last reply aren't shown again.
- **Numbers are checked as they are typed.** A number that isn't in the conversation or the data never reaches the screen. The model gets another try, and after that you see the tool's own fixed wording.
- **Suggestions have to exist.** You get one book unless you ask for more. It is looked up in Google Books and shown only if the title and author match. If they don't, the model picks another.
- **Nothing is saved twice.** Each reply is stored with the tool calls behind it, and the model sees them in later turns. Before that, answering *"ok"* to a logged entry could log it again.
- **Corrections are one step.** *"Make that 30"* replaces the last entry, and *"oops, I meant Atomic Habits"* moves it to the right book. If the new one doesn't fit, the old one is put back.

### Book resolution: a six-stage pipeline

`BookService.resolve_book` turns a loose title into one stored book. Stages run cheapest first, and the LLM is consulted only after a plain database lookup has failed. It never produces a book directly: stage 5 returns an index into real search results, or -1.

```mermaid
flowchart TD
    Start(["resolve_book('harry potter 1')"]) --> S0
    S0{"<b>0.</b> Matches a book shown<br/>in this session's last search?"}
    S0 -->|yes| Done(["return Book"])
    S0 -->|no| S1
    S1{"<b>1.</b> Title match in DB<br/>exact, then prefix, then substring"}
    S1 -->|hit| Done
    S1 -->|miss| S2
    S2["<b>2.</b> LLM normalizes the query<br/>and flags non-book queries"]
    S2 -->|not a book| Nothing(["return None"])
    S2 --> S3
    S3{"<b>3.</b> DB lookup again<br/>with the normalized title"}
    S3 -->|hit| Done
    S3 -->|miss| S4
    S4["<b>4.</b> Google Books search<br/>5 results, English only"]
    S4 -->|no results| Nothing
    S4 --> S5
    S5["<b>5.</b> LLM picks the best candidate<br/>or -1 for none"]
    S5 -->|none| Nothing
    S5 --> S6
    S6{"<b>6.</b> Already stored under<br/>this google_volume_id?"}
    S6 -->|yes| Done
    S6 -->|no| Save["INSERT into books"] --> Done

    style S2 fill:#2d3748,stroke:#f6ad55,stroke-width:2px,color:#fff
    style S5 fill:#2d3748,stroke:#f6ad55,stroke-width:2px,color:#fff
```

- Stage 0 runs before the six stages. If the user searched for *"ayn rand"* and then types *"The Fountainhead"*, they get the exact volume they were shown, not an edition the pipeline picks independently with a different page count.
- Stages 1 and 3 check the shared catalogue before going to Google. A title that matches a stored book at stage 1 costs one database query, with no LLM or HTTP call. Stage 3 catches titles that match only after normalization.
- Stage 6 deduplicates on `google_volume_id` (a `UNIQUE` column), not on title, so different phrasings of the same book converge on one row.
- The two LLM stages (highlighted) degrade instead of failing. With no credentials, or if the call errors, stage 2 uses the raw query and stage 5 takes the first result.
- A title the reader already tracks means the edition they track, whatever else the catalogue holds under that name. This is checked before any stage runs.
- A request that carries a volume id skips the pipeline: `BookService.resolve` looks the id up directly. The id comes from the REST `google_volume_id` field, from the button that adds a suggested book, or from the list on screen when someone says *"track the second one"*.

### BDUI protocol

The backend returns a typed element tree, not markdown. `frontend/src/components/BduiRenderer.jsx` switches on `element.type`: `text`, `composite`, `book_list`, `book_progress`, `progress`, `help_card`. The reply to *"I read 40 pages of Dune"* (progress data trimmed):

```json
{
  "type": "composite",
  "elements": [
    { "type": "book_progress",
      "data": { "title": "Dune", "pages_read": 40, "total_pages": 412, "progress_percentage": 9.71 } },
    { "type": "text", "style": "default", "content": "Logged 40 pages of Dune. You're at page 40 now." }
  ]
}
```

Next steps come separately, in `suggestions`, and appear as buttons above the message box. Most are a sentence to send. One can also name a tool, like the button under a suggested book:

```json
{ "label": "Add to my books", "action": "start_tracking",
  "payload": { "book_title": "Hyperion", "google_books_id": "<volume id>" } }
```

Tapping it sends an `action_click` message over the same WebSocket. It already says which tool to run and with what, so `RouterAgent` runs it directly and the LLM only writes the reply. The payload's `google_books_id` makes the tap resolve that exact volume. Each assistant reply is stored with its element tree in `chat_messages.ui_payload`.

WebSocket frames for one turn:

```
→ {"type":"auth","token":"<JWT>"}
← {"type":"auth_ok","user_id":"…","email":"…"}
→ {"type":"message","session_id":null,"message":"log 30 pages of dune","message_type":"text"}
← {"type":"element","element":{…}}           progress messages, then any cards
← {"type":"text_chunk","content":"…"}        the reply, as it is written
← {"type":"text_restart"}                    drop that text: another version follows
← {"type":"done","session_id":"…","response":{…},"suggestions":[…]}
```

`ping` gets `pong`. A failed turn gets `{"type":"error", …}` carrying an error element.

## Engineering decisions

- **Services depend only on Protocols, and one composition root builds everything.** `BookService` and `ReadingService` are constructed from Protocol-typed dependencies and never name a concrete class. `tests/test_architecture.py` enforces both halves. It fails if a module in `services/` imports from `repositories/`, `integrations/` or the LLM-backed `BookIntelligenceService`, and it fails if any module other than `app/core/dependencies.py` constructs one of those implementations. ([DESIGN.md §1](./DESIGN.md#1-protocol-based-dependency-injection), [Composition root](./DESIGN.md#composition-root))
- **Progress is derived from session rows and never stored.** `reading_sessions` has one row per logged entry. Pages read is a `SUM` at query time, and the percentage is computed from that and the book's page count. With no progress column, there is nothing to drift. Undo deletes the newest row, and lowering progress trims or deletes the newest rows. ([§6](./DESIGN.md#6-derived-reading-progress))
- **Login is an emailed code, with no passwords.** Six digits work once, for 10 minutes and at most five wrong guesses. Only a keyed hash is stored, and a wrong guess is counted even though the request fails. ([§3](./DESIGN.md#3-login-by-emailed-code))
- **The audit write shares the registration's transaction.** `/auth/verify` writes a new user and its `audit_log` row through two repositories on the same request-scoped connection, opened with `engine.begin()`, so both commit or neither does, and the response waits for that commit. Login writes `last_login_at` and its audit row the same way. ([Other decisions](./DESIGN.md#other-decisions-worth-naming))
- **One error boundary per chat turn.** `ws_chat` runs each turn in one transaction. Tools turn expected domain errors, such as an unknown book or too many pages, into ordinary replies. Anything unexpected propagates to one `try/except` in `ws_chat`, which rolls back the whole turn (user message, tool writes, assistant reply) and sends an error frame. LLM calls are the exception: the agent retries once if nothing has streamed yet, and the resolution pipeline falls back as described above. Over REST, `main.py` maps the same domain exceptions to 400, 401, 404 and 502. ([Other decisions](./DESIGN.md#other-decisions-worth-naming))
- **A bounded agent loop that Python checks.** The model may use tools twice before it has to reply. Cards are built from service results and never pass through the model. What the model does write is checked before it is shown or saved. ([§4](./DESIGN.md#4-langchain-router-agent))

## Deployment

The root `Dockerfile` builds one image that serves the API, the WebSocket and the built frontend from one origin. `render.yaml` runs it on Render with a hosted PostgreSQL such as Neon; the container applies `init_db.sql` each time it starts.

- **Secrets to set:** `DATABASE_URL` (a plain `postgresql://` URL works; use the direct connection, not the pooled one), `OPENAI_API_KEY`, `GOOGLE_BOOKS_API_KEY` and `RESEND_API_KEY`. Resend also needs DNS records for the domain in `EMAIL_FROM`. Render generates `JWT_SECRET_KEY`.
- **Daily caps:** `DAILY_REQUESTS_PER_USER`, `DAILY_REQUESTS_TOTAL`, `DAILY_SIGNUPS_TOTAL`, `DAILY_DEMOS_TOTAL`, `DAILY_CODES_PER_EMAIL` and `DAILY_CODES_TOTAL` bound what a public instance can spend. They reset at midnight UTC and default to 0 (unlimited). Over the limit, REST returns `429` and the chat replies with the reason.
- **Demo guests:** each visitor gets their own account, so nobody sees anyone else's changes. The login lasts 15 minutes, and guests older than a day are deleted when the next one starts.
- **Releases:** pushing to `deploy-production` deploys once GitHub Actions passes. It runs both test suites, then builds the image and starts it against an empty PostgreSQL.
- **Health checks:** point the host at `/livez`, which leaves the database idle. `/health` also checks the database.

## Known limitations

- **It can still misread you.** The [evals](#evals) measure how often. Every change shows a card, and *"undo that"* takes back the last entry.
- **The number check has edges.** It can't tell a right number from a wrong one that also appears in the data, and it doesn't read numbers written as words.
- **Undo knows entries, not changes.** *"Undo that"* removes the last entry. After moving a book back or removing it, that is an earlier entry, not the change itself.
- **Only reading is stored.** Goals, reminders, ratings and notes aren't supported, and the agent says so.
- **Dates are in UTC.** "Today" can be a day behind or ahead of the reader's own.
- **Book data follows Google Books.** Search keeps English-language results only, and a volume with no page count is stored as 500 pages, so progress on it is approximate.
- **Past conversations aren't shown in the UI.** A page reload starts a new chat session. `/chat/sessions` and `/chat/history` exist, but the frontend doesn't call them.
- **No token revocation.** JWTs expire after 7 days, or 15 minutes in the demo; logout only removes the token from the browser.
- **No migrations.** `init_db.sql` only adds what is missing, so changing or dropping an existing column needs a manual step. In development, run `uv run python -m app.init_db` after pulling a schema change.

## Tests

```bash
cd backend
uv run pytest        # 361 tests, about 5 s

cd ../frontend
npm install
npm test             # 37 tests (Vitest + Testing Library)
```

The backend suite needs no database, network, LLM or `.env`. Repositories, the Google Books client and the LLM are in-memory fakes, and the REST routes and the WebSocket handler run in-process.

| Area | Tests |
|------|------:|
| Chat agent, tools and turn handling | 138 |
| Domain services (`BookService`, `ReadingService`) | 91 |
| REST and chat adapter equivalence | 47 |
| Auth (codes, tokens, email and routes) | 31 |
| Matching titles, authors and editions | 24 |
| Mappers | 9 |
| Public deployment (caps, input sizes, config) | 10 |
| Demo guests and the Google Books key | 7 |
| Architecture (import, construction and transaction rules) | 4 |

### Evals

The tests above use a scripted model, so they can't say whether the agent understands people. `backend/evals` can. It runs 259 conversations through the real model, against a real database and a fixed catalogue of books, and compares what was saved, said and shown with the right answer. *"My friend read 100 pages of Dune"* has to save nothing. *"Actually make that 30"* has to change the last entry and nothing else. *"How far am I in Dune?"* has to be answered without a card.

| Two runs, `gpt-6-luna` | |
|---|---:|
| Conversations handled correctly | 516 of 518 |
| Median time to the first words or card | 0.7 s |
| Median time to a full reply | 1.3 s |
| Replies that type out live | 99% |

That flatters it, because the prompt and the checks were tuned on most of these conversations. On 44 it had never seen, an earlier version got 95%. They have since joined the set.

The evals need an API key and an empty database of their own. They refuse to run on one that has books in it, and leave it empty again. A full run takes about two minutes and costs about three US cents.

```bash
docker compose exec postgres-db createdb -U user evals

cd backend
export DATABASE_URL=postgresql://user:password@localhost:5433/evals
uv run python -m app.init_db
uv run python -m evals.run                  # all of them
uv run python -m evals.run logging talking  # only these groups
```

They can also be started from the Actions tab, if the repository has an `OPENAI_API_KEY` secret.

## Tech stack

| Layer | Technology |
|-------|------------|
| API | Python 3.12, FastAPI (async), WebSocket streaming |
| Database | PostgreSQL 15, SQLAlchemy Core, asyncpg |
| LLM | LangChain with Azure OpenAI or OpenAI (tool calling, structured output) |
| Auth | Emailed codes (Resend), JWT (python-jose) |
| External data | Google Books API via httpx |
| Frontend | React 18, Vite |
| Tooling | uv, pytest, pytest-asyncio, Vitest, Docker Compose |

## Project structure

```
backend/app/
  routers/        REST and WebSocket endpoints
  chat/           RouterAgent, tool schemas and handlers, BDUI builders, chat persistence
  services/       BookService, ReadingService, AuthService, BookIntelligenceService (LLM)
  interfaces/     Protocol definitions
  repositories/   SQLAlchemy Core queries
  integrations/   Google Books client
  domain/         mappers from DB rows and API responses to models
  schemas/        Pydantic models
  core/           composition root (dependencies.py), domain exceptions
  config/         settings, LLM provider selection
backend/tests/    pytest suite; in-memory fakes in conftest.py
backend/evals/    conversations that score the agent with the real model
frontend/src/
  components/     ChatPage, BduiRenderer, cards
  hooks/          useChatWebSocket (auth, reconnect, ping, stream assembly)
  services/       auth API calls
  config/         API and WebSocket URLs
  styles/         CSS
docs/             demo GIF
```

## Further reading

[DESIGN.md](./DESIGN.md) covers each decision in more depth, including what it costs and when I would change it.

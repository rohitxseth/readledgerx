# ReadLedger design

The key decisions behind ReadLedger, the reasoning for each, and what it costs. The
[README](./README.md) has the overview.

The through-line for most of what follows: **push decisions to the boundary, keep the
middle pure.** Input is validated where it enters, I/O happens behind interfaces, and
the business logic in between is ordinary Python that runs in milliseconds under test.

---

## 1. Protocol-Based Dependency Injection

**Files:** `app/interfaces/repository_interfaces.py`, `app/interfaces/client_interfaces.py`

Python's `typing.Protocol` lets you define structural interfaces — a class satisfies a
Protocol just by having the right method signatures, with no inheritance required.

```python
# Before: service was tightly coupled to concrete classes
class BookService:
    def __init__(self, conn: AsyncConnection):
        self.repo = BookRepository(conn)         # concrete — can't swap for tests
        self.google_client = GoogleBooksClient() # concrete — hits real HTTP

# After: service depends on abstractions
class BookService:
    def __init__(
        self,
        repo: IBookRepository,
        search_client: IBookSearchClient,
        intelligence: IBookIntelligence,
    ):
        ...
```

### Why Protocol and not ABC?

Both give you dependency inversion. The difference is **which direction the import
arrow points**, and that turns out to matter.

With an ABC, a fake has to inherit from the abstraction, so the test module must import
from production code:

```python
from app.interfaces.repository_interfaces import IBookRepository  # test → production

class FakeBookRepository(IBookRepository):   # inheritance couples them
    ...
```

With a Protocol, the fake declares nothing and imports nothing:

```python
class FakeBookRepository:                    # no import, no base class
    async def get_by_id(self, book_id): ...
    async def get_by_title(self, title): ...
```

`tests/conftest.py` is written this way on purpose — it defines a fake for every repository
and for the search client, and **none of them import the interfaces they satisfy**. The
conformance is checked by the type checker statically, and by the fact that the service
under test actually calls the methods.

That yields three concrete properties:

1. Services depend on abstractions, not on a database driver — **DIP**
2. Swapping an implementation (in-memory for tests, OpenLibrary for Google Books)
   requires zero changes to service code — **OCP**
3. Unit tests need no database, no network, and no mocking framework — **testability**

The whole `backend/tests` suite runs in about three seconds, with no database and no
network. That is the payoff, and it is the reason to prefer the structural interface.

**The honest caveat:** `@runtime_checkable` makes `isinstance(x, IBookRepository)` work,
but it only verifies that *method names* exist — it does not check signatures, argument
types, or return types. A fake with the right names and wrong arguments passes
`isinstance` and fails at call time. Static checking is what actually enforces the
contract here; the runtime check is a convenience, not a guarantee. It is worth knowing
that before leaning on it.

**When I would use an ABC instead:** when there is real shared behaviour to inherit, not
just a contract to satisfy. Protocols give you a shape; ABCs give you a shape plus an
implementation. Nothing in this codebase needed the second one.

---

## 2. Domain Mappers

**Files:** `app/domain/mappers.py`

Mappers are pure static classes responsible for one thing: converting a raw DB row (or
API response) into a domain model.

```python
class ReadingSessionMapper:
    @staticmethod
    def from_db(row: dict) -> ReadingSession:
        return ReadingSession(
            id=row["id"],
            user_id=row["user_id"],
            book_id=row["book_id"],
            pages_read=row["pages"],
            session_date=row["read_on"],
            created_at=row["created_at"],
        )
```

The key benefit: if a DB column is renamed, you change the mapper — nothing else. The
domain model doesn't know about DB column names, and the repository doesn't know how to
construct domain objects.

`pages_read` and `session_date` are the pattern doing real work: the database columns are
`pages` and `read_on`, and the mapper is where that translation lives.

---

## 3. Login by Emailed Code

**Files:** `app/services/auth_service.py`, `app/repositories/login_code_repository.py`,
`app/integrations/resend.py`, `app/routers/auth.py`

There are no passwords. `POST /auth/code` emails a six-digit code, and `POST /auth/verify`
exchanges it for a JWT. The code proves that the reader owns the address, so logging in and
registering are one flow. If there is no account yet, `/auth/verify` answers
`{"name_needed": true}` and the client sends the same code again with a name. An account
exists only once its email is proven.

Six digits are easy to type and easy to guess, so the rules around them carry the security:

- A code works once, for 10 minutes. Five wrong guesses use it up.
- Only an HMAC of the email and the code is stored, keyed with the JWT secret. A plain hash
  would protect nothing, because there are only a million codes to try.
- `/auth/code` answers the same for every address, so it doesn't reveal who has an account.
- Asking again within a minute sends nothing. The first code still works, and a second one
  would cancel it while its email is on the way.
- Daily caps per address and in total keep one visitor from flooding an inbox or using up
  the email quota.

**A wrong guess is returned, not raised.** An exception would roll back the request's
transaction and the count of wrong guesses with it, which would leave a code open to
unlimited guessing. The route returns a 401 response instead, so the count commits. The row
is read with `FOR UPDATE`, so parallel guesses wait for each other rather than all seeing
the same count.

`AuthService` takes an `ILoginCodeRepository` and an `IEmailClient`, both Protocols. The
tests pass an in-memory store and an inbox they can read the code from. Without a
`RESEND_API_KEY`, `ResendClient` writes the code to the log, so local development needs no
email account.

The request schema lowercases the email, so `Reader@Example.com` and `reader@example.com`
are one account.

**The trade-off:** the inbox is the only way in. A late or filtered email keeps a reader out
until it arrives, and anyone who can read the inbox can log in. The second is equally true
of a password with a reset link.

---

## 4. LangChain Router Agent

**Files:** `app/chat/router_agent.py`, `app/chat/tools.py`, `app/chat/prompt.py`

The chat interface is backed by an LLM agent that uses tool-calling to map what someone
says onto backend operations, then replies in its own words. Per message:

1. Build the model input: the system prompt, the dates of the last week, the reader's
   books, the 20 most recent earlier messages with the tool calls behind each reply, then
   the current message and a reminder to answer in its language
2. Stream from the LLM with seven tool schemas bound
3. If it calls tools → run them, show their cards, hand the results back and ask again
4. If it writes text → check it as it streams. The reply comes first, and the lines below it
   are what the reader may want to say next

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as Agent
    participant LLM
    participant S as Services
    participant DB as PostgreSQL

    B->>A: "I read 40 pages of Dune"
    Note over A,DB: one transaction for the whole turn
    A->>LLM: today's date, their books, the conversation, 7 tool schemas
    LLM-->>A: log_reading{basis:"read_it", book_title:"Dune", author:"Frank Herbert", pages:40}
    A->>S: resolve("Dune", "Frank Herbert"), then log_reading(add, 40)
    S->>DB: INSERT reading_sessions
    A-->>B: element: the progress card
    A->>LLM: the tool's result
    LLM-->>A: "Logged 40 pages of Dune. You're at page 40 now."
    A-->>B: text_chunk: the reply, each number checked as it streams
    A->>DB: the reply, its elements and its tool calls
    A-->>B: done
```

### The loop is bounded, and it used to be a single pass

The first version made one routing call per message. Tool results went straight to the
screen and the model never saw them, which kept cost flat and made it impossible for the
model to garble a number. It also made the app feel like a form. *"Log 10 pages of
whatever I read most recently"* showed the book and logged nothing. *"How many pages did
I read this week?"* listed every book. *"I'm giving up on Atomic Habits"* deleted it.

Now the model sees each result before it replies or acts again, for at most three calls
(`_MAX_LLM_CALLS`). The last one is made with `tool_choice="none"`, so a turn cannot end
on a tool call. A call repeated with the same arguments in a later step is not run
twice.

It costs time and tokens. A message went from about 1,800 tokens to 6,200, nearly all of
them cached, and a full reply from 0.6 to 1.5 seconds at the median. Something is on screen
after about 0.7: a card appears as soon as its tool has run, and words as they are written.

What the loop does not get is the arithmetic. *"What is my most read book?"* is answered
from totals that Python worked out and put in the prompt, and *"when will I finish at 30
pages a day?"* by `reading_stats`. *"Only 40 pages left"* is passed on as `pages_left`,
because the model once subtracted it wrongly, and *"I'm on page 250"* as `on_page`, so that
moving it to another book doesn't add 250 pages there. The model picks the question;
`ReadingService` computes the answer.

### The model says why, Python decides

Letting the model talk made it easier to see how eager it was to save. *"My friend read
100 pages of Dune"* was logged as the reader's own, followed by a reply saying it hadn't
been. *"I love Dune, 10/10"* marked it finished at 100%. Rules in the prompt helped and
did not hold.

So `log_reading` and `start_tracking` require a `basis`, the first field the model fills
in: `read_it`, `correction`, `plan_or_opinion`, `someone_else`, `gave_up`. The model is
good at that question once it is asked, and a refusal is then a dictionary lookup in
`tools.py` rather than a hope. Turning on the model's own reasoning would be the usual
fix, but the model in use doesn't accept tools and reasoning together on the chat
completions API.

Three more cases where the prompt was not enough:

- **Corrections are one operation.** *"Make that 30"* was first an undo followed by a log.
  When the log was refused, the undo had already happened and an entry was gone.
  `ReadingService.log_reading(action="replace")` does both inside a savepoint, so a refused
  correction changes nothing. It repeats the kind of change it corrects. After *"take 12
  pages off Dune"*, *"oops, I meant The Hobbit"* takes them off *The Hobbit* instead of
  adding them. After a removal it removes the book that was meant, and after a book was
  added it swaps the two.
- **A new entry is not a correction.** About one plain entry in twenty that named an earlier
  day came back as a replacement, which would have overwritten the last one. Once it began,
  it spread, because the model copies what it sees: in one conversation on the live site, 17
  of 18 books were lost that way. So when the model says the reader *read*
  something, and the message names another day, or another book with its own number of pages,
  it is saved as a new entry, whatever action the model asked for. The conversation is stored
  the way it was saved, so there is nothing to copy.
- **Only what was saved can be corrected.** *"I read 5000 pages of Dune"* is refused, and
  *"sorry, 50"* used to replace the last entry that had been accepted, perhaps of another
  book. Each stored call now says whether it failed, and correcting a failed one tries it
  again.
- **One message takes back one entry.** After *"sorry, that was Sapiens"* the model sometimes
  corrected the entry and undid it as well, which took back two. A correction that follows an
  undo now only adds, and an undo that follows a correction does nothing.
- **A reply is said once.** About one reply in a hundred came back twice, as two versions of
  the same sentence on separate lines. If the first line ends a sentence, it is the whole
  reply. If it doesn't, as in a verse or a list, the lines below belong to it.

### Words or cards

Once the model could write a good sentence, most of the cards around it were noise. Asked
what each book was about, it showed the same three cards as the reply above, and seven
replies in ten in the evals carried at least one. Cards are now for looking at or choosing
from: books the reader asked to see, search results, a suggestion, and whatever was just
saved. Everything else is words.

Three things make that hold:

- **The answer is already there.** The prompt has the reader's books and the totals, so
  *"how far am I in Dune?"* needs no tool, no card, and one call instead of two.
- **The model says what was asked.** `show_progress` and `search_books` take a `basis` as
  well. When it says the reader asked a question, no cards are shown. As a rule in the
  prompt this held about half the time for *"what does each book point at?"*. As a field it
  has held in every run since.
- **Nothing is shown twice in a row.** A lookup whose books were all in the previous reply
  adds no cards. The comparison includes pages read, so a book that has moved on is shown
  again. Anything that saves always shows its card.

### What the reply may say

Every number in a reply has to appear in the conversation, the results or the reader's own
records. Replies stream, so the check runs on the stream: text stops at a number until the
number is complete, and one that isn't in the data is never sent. The client then drops the
text it has (`text_restart`), the model is told which number was wrong, and it tries again
if it has a call left. After that the tool's own fixed sentence is shown, which is also what
happens when the reply call fails. In the evals, about one reply in four hundred is taken
back.

Numbers inside quotes and titles are ignored: *"I read 20 pages"* may be an example, and
*1984* is a book. Years are ignored too. Without that, *"when was Dune published?"* was
answered with *"I don't have reliable publication details"*, after 1965 had been taken back.

The check is deliberately crude, and it is worth being clear about what it misses:

- It passes a wrong number that happens to appear somewhere in the data.
- It rejects right ones the model added up itself, such as *"25 pages in all"* after logging
  10 and 15.
- It only reads digits. *"About a week"* goes unchecked.

### Remembering what was done

Earlier turns used to reach the model as text: what was said, and which books were on
screen. The tool calls behind a reply were left out, so the conversation read as though
someone had reported 20 pages and only been told *"nice"*. The prompt says that nothing is
saved without a tool, and the model drew the obvious conclusion. *"Ok"*, sent after a saved
entry, saved it again, four times out of four. More rules in the prompt only moved the
problem to other phrasings.

`chat_messages.tool_calls` now keeps each reply's calls with their results, and history is
replayed in the form the model was trained on: the call, its result, the reply. In 240
follow-ups to a saved entry, from *"thanks!"* to *"did you save it?"*, nothing was saved
twice. Two were still misread as corrections, both of them *"wow really?"*.

### Dates

The model used to turn *"yesterday"* into a date itself. On 1 January 2027 it wrote
2026-01-01 in 23 tries out of 25. Every run before that had been in December, where it got
this right. Giving it the right date in the prompt only halved the misses.

So it now passes on `today` or `yesterday`, and code works out the date before anything is
saved or remembered. For *"on Sunday"* or *"three days ago"* it picks from a list of the last
seven days. That list is left out of the number check, or every *27* would count as data.

A day still to come is refused, because *"next Tuesday"* used to be saved as if it had
happened. Tomorrow is allowed: it may already be tomorrow where the reader is.

### Languages

A reply follows the language of the latest message. As a rule in the prompt this didn't
hold: after one message in Hindi, questions in English were mostly answered in Hindi,
because the conversation so far outweighed the rule. A short reminder right after the
message fixed that in the evals, and then failed on the live site in 7 tries out of 18. The
evals that switched to English had all begun in Hindi, and those chats in English. The
reminder now spells it out, *"If their last message is in English, reply in English…"*,
which was right 130 times out of 132, and the evals have mixed chats too. Straight after a
reply in Hindi, where it is hardest, about one in forty still goes wrong.

Detecting the script in code did as well, but it would take a Hindi sentence about *Atomic
Habits* for English.

Plenty of people type Hindi in Latin letters, and were answered in Devanagari. An example in
each alphabet, in the prompt, fixed it for questions. *"Aaj maine Dune ke 15 pages padhe"*
still went wrong in 8 replies of 20. The language is hard to detect in code, but the letters
aren't. When a message has only Latin ones, the reminder now ends with *"Write all of it in
Latin letters"*, and none of 48 replies went wrong. It names no language, because a reminder
about Hindi in Latin letters brought back the Hindi answers to English questions.

The reminder changed something else. After removing a book, the model said it had failed in 6
tries out of 24. The tool answered *"I've removed…"*, where every other one says *"Logged…"*
or *"Changed…"*. With *"Removed…"* it was right 20 times out of 20.

### Suggestions

*"What should I read next?"* used to be intercepted with a regex and declined, because the
model laundered it into searches like `search_books("fiction")`, which returned library
catalogues. The model knows books well; what it can't be trusted with is whether one
exists. `recommend_books` therefore takes titles and authors, looks each one up in Google
Books, and shows only those where `is_same_book` agrees on the title and the author. Page
counts, covers and ids come from Google. When a book can't be confirmed, the tool raises
`TryAgain`, whose message goes to the model instead of the reader, and the model names
another. The same happens when it names none.

It used to show four. Four cards with a reason each is a search result; a friend names one.
The model now passes how many were asked for, one by default, and the sentence it would
say. That sentence is the reply, so there is nothing left for a second call to add, and a
suggestion takes 1.6 seconds instead of 2.6.

### What to tap next

Every reply comes with a few buttons above the message box, and readers turned out to use
them more than the keyboard. They started out fixed for each tool, and *"How about last
week?"* offered the same question again. Then code picked them from the reader's own books.
That got the buttons that save something right, and did little for the others: *"What's Dune
about?"* was followed by *Show all my books*. So each side now does what it is good at:

- **Code offers what saves**: *I read 20 pages of Dune*, *Undo that*, *Add to my books*.
  These are built from a book the reader has, was just shown or just talked about, and carry
  a tool with its arguments. The tool runs at once and the model only writes the reply. That
  takes one call instead of two, about half the time, and it can't be misread. When the
  model still passed taps on, *Start Tracking* once marked the book finished as well. A test
  presses every one of them, five taps deep, and checks that it works and leads somewhere
  new.
- **The model writes the questions.** *"Is it hard to get into?"* follows *"What's Dune
  about?"* only for someone who has read the conversation. It adds four lines below its
  reply, in the same call, so they cost about 30 tokens and arrive 0.2 seconds after the
  text.

`blend` in `app/chat/suggestions.py` puts them together. The buttons that save keep their
place, the questions fill the rest, and a line that repeats one of the buttons is dropped.
Code still picks questions of its own. The model is told what they are, because one that it
repeats word for word keeps its faster button, and they stand in when it writes none.

Some of this needed more than one try:

- **The model copies what it sees.** Replies are stored without the four lines, and in long
  chats it soon left them out as well, in 7 replies of 13. Telling it that they had been cut
  drew its eye to those replies: the lines came back, and a third of the English questions
  after a Hindi message were answered in Hindi. Now the reminder about the language, which
  follows every message, ends by asking for them.
- **Logging takes three taps, and no model until the last.** *Log pages* asks for the book,
  then the amount. It used to skip the books read that day, so the one being read was the
  one it didn't offer.
- **The number of pages is what they usually read in one go**: the median of the last five
  entries for that book. Totals per day would feed on themselves. Tap 20 twice and tomorrow
  it would say 40.
- **After a search, the reply decides.** The book to track is the one it points to. The
  model's own label for the search was no guide. It sometimes called *stoicism* a title,
  because there is a book with that name. There are in fact several, so the author named in
  the reply settles which one a tap adds.
- **Search ideas ask for one book.** *Another book by Frank Herbert* always brought a list of
  everything he wrote, including the one being read. *Another good book by Frank Herbert* is
  taken as a request for a pick, and a pick is looked up before it is shown.
- **A question gets its answers.** After *"Want me to take it off your list?"* the first
  button is *Yes, please*.

The ones on the opening screen come from `GET /chat/suggestions`. If that fails, the page
shows three general ones.

The buttons from code are in English, so a tap counts as a message in English and the reply
follows, even in a chat that was in Hindi. Asking the model to keep to the language they type
in worked most of the time, and now and then produced Hungarian. The questions it writes are
in the language of the reply.

### Determinism where determinism is cheap

`"help"` and its variants are intercepted before the LLM is called at all and answered
with a fixed help card. A known question with a fixed answer should not cost a network
round-trip or risk a rephrasing. The intercept runs before the check for LLM credentials,
so help keeps working even when no model is configured.

*Search books* and *Log pages* are answered the same way, because all they need is a
question back, with a few answers to pick from.

The same instinct shapes the retry policy: two attempts with a short backoff, then the
fixed text if a tool has already run, or a plain error element if not. An LLM call is
treated as what it is — an unreliable network dependency — rather than as a function call.

### Measuring it

Unit tests use a scripted model, so they show that the loop works, not that the model
understands anyone. `backend/evals` does that: conversations run through the real model
against a real database and a fixed catalogue of books, then compare what was saved and
said with the right answer.

The single-pass version got 64% of the first 162 right and this one gets all of them, which
flatters it, because failures in that set are what the prompt and the checks were fixed
against. On 44 more that neither version had seen it was 60% against 95%. Those 44 turned
up one more fault, *"finished Dune"* followed by *"oops, I meant The Hobbit"*, and then
joined the set. The runner also reports time and tokens per message, so what a change costs
shows up next to what it buys.

It records what was shown and when, too, which is how the change to words was judged: on
the same 245 conversations, replies that type out live went from 15% to 99%. It also showed
what that change broke. An early draft answered *"how much is left now?"* by logging the
last entry again in 10 tries out of 60, and looking into that turned up the *"ok"* bug
above.

One run says little about any single conversation, because a case that fails one time in ten
usually passes. A rule that affects what is saved is only kept after the conversations
around it have been repeated many times.

---

## 5. Backend-Driven UI (BDUI)

**Files:** `app/chat/ui.py`, `frontend/src/components/BduiRenderer.jsx`

Chat responses are structured JSON element trees, not raw HTML or markdown strings:

```json
{
  "type": "composite",
  "elements": [
    {"type": "book_progress", "data": {...}},
    {"type": "text", "content": "Another 50 pages of Dune down.", "style": "default"}
  ]
}
```

The frontend's `BduiRenderer` switches on `element.type` and renders the matching React
component: `text`, `book_progress`, `book_list`, `help_card`, `progress` or `composite`.

They travel over one WebSocket. The frames of one turn:

```
→ {"type":"auth","token":"<JWT>"}
← {"type":"auth_ok","user_id":"…","email":"…"}
→ {"type":"message","session_id":null,"message":"log 30 pages of dune"}
← {"type":"element","element":{…}}           progress messages, then any cards
← {"type":"text_chunk","content":"…"}        the reply, as it is written
← {"type":"text_restart"}                    drop that text: another version follows
← {"type":"done","session_id":"…","message_id":"…","response":{…},"suggestions":[…]}
```

`done` is sent once the turn is committed, so a client that has seen it can rely on it.

### When WebSockets are blocked

Some company networks refuse WebSockets or leave them hanging, and the demo used to sit at
*"Connecting…"* there. If the socket is refused, or isn't ready after five seconds, the
client now posts each message to `/chat/message` and reads the same frames from the
response as it streams. Both routes call `_take_turn`, so the limits, the transaction and
the errors are the same. A socket that has worked before is reconnected, not replaced.

Two transports are one more than the app needs. If one had to go it would be the WebSocket,
which only saves a token check and a request per message.

### Why not just return markdown?

That was the obvious alternative, and rejecting it is the actual decision here.

A chat reply in this app is often not just prose — it is *"here is a progress bar, a book
cover, and something you can do next."* Markdown can only describe that as text. Getting a
real progress bar out of a markdown reply means the client has to pattern-match the
model's output to decide what widget to draw, which makes the UI a function of LLM
phrasing. It breaks the moment the model words something differently.

The element tree inverts that. The backend already knows it just logged 40 of 412 pages,
so it says `book_progress` and the client draws a progress bar. **The LLM's phrasing
affects only the text element, never the structure of the response.** An LLM that has a
bad day produces an awkward sentence next to a correct progress card, rather than a
missing progress card.

### What it buys

- **New widgets don't need a coordinated deploy.** A new element type is a backend change
  plus one `case` in the renderer — no feature flags, no version negotiation.
- **Interaction is uniform.** A reply's `suggestions` appear as buttons above the message
  box. Some send a sentence. Those that carry an `action` and a `payload` send them back as
  `action_data` through the same connection, and the agent handles it as another turn, one
  that starts with the tool already chosen. Only `sign_up`, offered when a demo runs out of
  messages, stays in the client. The chat UI needs no endpoint per button. The
  REST API (§8) is a separate adapter for programmatic clients, not something the chat UI
  calls.
- **Responses can be replayed.** Elements are persisted in `chat_messages.ui_payload`, so a
  past conversation could be shown again with its original cards rather than as a flattened
  transcript. Nothing does this yet: a page reload starts a new session.

### What it costs

- **The backend owns presentation now.** A copy tweak or a spacing change becomes a
  backend deploy. The clean layering above stops at `ui.py`, which is a presentation
  concern living in the service tier.
- **Version skew is a real risk.** An old client that doesn't know an element type renders
  nothing. `BduiRenderer` returning `null` for unknown types makes that a silent blank
  rather than a crash — the failure mode is chosen, but it is still a failure mode.
- **The payload is now a schema.** Old rows in `ui_payload` must stay renderable forever,
  so element shapes can only ever gain fields. Renaming a field means migrating history.
  Replies once ended in a row of buttons, an `action_buttons` element. The code is gone, old
  rows still have it, and the renderer skips it.
- **It only pays off for generated UI.** For a CRUD screen this would be pure overhead.
  It earns its keep here because the server decides what the response *is*, turn by turn.

---

## 6. Derived Reading Progress

**Files:** `backend/init_db.sql`, `app/repositories/reading_repository.py`

**There is no `progress` column anywhere in the schema.** Progress is derived from session
rows, never stored: `reading_sessions` holds one row per *"I read N pages on date D"*, and
every number the UI displays is computed from those rows at read time:

```sql
SELECT books.page_count           AS total_pages,
       SUM(reading_sessions.pages) AS pages_read,
       MAX(reading_sessions.read_on) AS last_read_date
FROM reading_sessions JOIN books ON ...
GROUP BY books.id
```

### Why derive instead of store

A stored `pages_read` counter and the sessions that produced it are two sources of truth
for one fact, and they drift. Every write path has to remember to update both; a failure
between the two writes leaves them inconsistent, and nothing detects it because each
looks fine on its own. The bug that results — *"my total says 340 but my sessions add up
to 290"* — is invisible until a user reports it, and unfixable after the fact because you
cannot tell which number was wrong.

Deriving the total makes that class of bug unrepresentable. The sum **is** the progress;
there is nothing for it to disagree with.

Three things follow from it that are worth having:

- **Undo is exact.** `undo_last_log` takes back the latest change, whichever book it was
  for. A new entry is one row to delete. Lowering progress or removing a book first copies
  the rows it touches to `reading_removals`, and undo puts them back with their own dates.
  Before that table, undo always deleted the newest row, so *"undo that"* after a removal
  took an entry from another book. Rows are stamped with `clock_timestamp()` rather than
  `now()`, which is fixed for a whole transaction, so two books logged in one message still
  have an order.
- **Corrections are natural.** *"I meant 20, not 40"* replaces the newest row, and *"take 12
  pages off"* walks the sessions backwards from the most recent and trims them. With a
  stored counter it is arithmetic on a number nobody can audit; here it is an operation on
  the records that produced it.
- **History is free.** Pages this week, the recent pace on one book and a finish date were
  added later as one query over a table that already existed, with no migration and no new
  writes (`ReadingService.get_stats`).
- **Tracking with zero progress is representable.** `start_tracking` inserts a session of
  `pages = 0`, which is why "tracked but not started" is a real state and the
  `not_started` filter has something to filter. With a counter, "0" and "absent" are the
  same value.

### What it costs

- **`read_on` is a `DATE`, so the session rows alone cannot order two books read on the
  same day.** Progress therefore also carries `MAX(created_at)` as `last_session_at`, purely
  to break that tie when ranking by recency. Worth knowing that the table's natural
  key is coarser than it looks.
- **Every progress read is an aggregate.** Acceptable at this size, with
  `idx_rs_user_book` covering the grouping. At a scale where a user has tens of thousands
  of sessions, this wants a rollup table or a materialized view — reintroducing the stored
  total deliberately, as a *cache* that can be rebuilt from the session rows, rather than as a
  second source of truth.
- **Corrections rewrite rows rather than adding them.** `reduce` and `set` UPDATE and
  DELETE existing sessions, so the table reflects current progress, not a history of
  every edit. The sum stays correct either way. What they take off is kept for undo, and
  nothing else reads it. If an audit trail of corrections mattered, they would become
  compensating rows instead — which also means relaxing `CHECK (pages >= 0)`.

---

## 7. From a Title to One Exact Book

**Files:** `app/services/book_service.py`, `app/services/book_intelligence.py`,
`app/domain/matching.py`

Turning *"harry potter 1"* into one specific Google Books volume is the hardest problem in
the app. `BookService.resolve` tries the surest answer first and stops at the first one that
fits:

| # | Step | Cost |
|---|-------|------|
| 1 | The id behind a button, or beside a book in a list on screen | at most one query |
| 2 | A book this reader already tracks | one query |
| 3 | A book they were just shown | in memory |
| 4 | The LLM names the book, if nobody said who wrote it, and flags what isn't a book | one LLM call |
| 5 | Google Books by title and author, then the best edition | one HTTP call, two if the first misses |
| 6 | The LLM picks from the results, if none of them has that title | one LLM call |

Steps 4 and 6 are rare. The chat model passes the author along with the title, because it
usually knows, so a new book takes one search and no extra LLM call. It used to take four
calls and about five seconds.

### What it used to do

The first version looked in the database before anything else, with
`LOWER(title) LIKE '%…%'`, as a cache. It was cheap, and wrong in a way that took a real
conversation to notice. *"30 pages of It by Stephen King"* was logged to *The Hobbit*, which
has "it" in it. The author was never passed on, so *Wings of Fire* by A. P. J. Abdul Kalam
became a novel about dragons, and saying *"no, the one by Kalam"* found the same one again.

Two decisions follow from that:

- **A match is the same title and the same author, or it isn't a match.** Titles are compared
  whole, ignoring case, accents, punctuation, spacing and a leading *the*, with or without
  the subtitle. *"Sapiens"* is *"Sapiens: A Brief History of Humankind"*, and *"Dune"* is not
  *"Dune Messiah"*. Authors match if they share a name, because Google lists the same person
  as *Amish* and *Amish Tripathi*, or *J. R. R.* and *John Ronald Reuel Tolkien*.
- **Stored books are a fallback, not a shortcut.** `books` is shared by everyone, so a cache
  hit meant that the first edition anyone had added became the edition for all. Now it is
  used only when Google Books is down or over its quota. That costs a search the first time
  a reader mentions a book.

### The best edition

Google returns every edition it knows, with booklets and summaries under the same title. The
first result for *The White Tiger* has 16 pages. `best_edition` drops editions whose length
is less than half or more than twice the median of the ones that match, prefers the exact
title, and then takes Google's order. If the winner has no cover, it borrows one from another
edition, from one with that exact title if it can. *The White Tiger* once wore the cover of
its Hindi translation.

On Google's results for 38 popular books, this found 37 with the first search, all with a
cover and 36 with a length. The other one, *Becoming*, was buried under its own summaries,
which is what the second search is for: it asks for the title and the author as separate
fields. What it finds is the edition for young readers, the only one in Google's results.

A volume without a page count is stored as 500 pages, because progress needs a total. In
search results it has no length at all, rather than a made-up one.

### Searching for one book

*"Search for War and Peace by Leo Tolstoy"* used to show what Google finds for those words:
first two editions with the author's name in the title, of 2,407 and 2,127 pages, and then a
summary. A search for one book now takes step 5 as well, and shows its best edition alone.
*"How many pages is War and Peace?"* gets its answer the same way.

The model says who wrote the book, and leaves that empty for an author, a topic, a series or a
title that several books share, such as *Wings of Fire*. Those still get a list.

### What the reader was shown

A title is ambiguous when they are replying to something on screen. Searching *"ayn rand"*
shows The Fountainhead at 740 pages, and typing *"The Fountainhead"* used to look it up
again and track a 754-page edition they never saw. So search results are part of the
conversation's state. `execute_search_books` writes the volumes it displayed into session
metadata, and a title or an id is matched against those before Google is asked.

Buttons that name a book carry its `google_books_id`, and a tap resolves that id directly.
*"Track the second one"* works the same way: the lists on screen are part of the model's
input with their ids, and an id is used only if it belongs to a book that was actually shown.
The book keeps the page count it was shown with, because Google can report a different one
when asked for the volume itself.

### Two LLM calls, two different jobs

They are deliberately not merged into one prompt. **Naming** (step 4) is open-ended
generation: it turns a loose string into a title and an author, and decides whether the
request is about a book at all. **Selection** (step 6) is constrained classification: given
real candidates, return an index. Both use structured output (`with_structured_output`), so
the response is a validated Pydantic model rather than a string to be parsed.

Keeping them separate means that selection cannot invent a book: it returns an index into a
list the backend already holds, or `-1`. The model chooses among real options rather than
producing a title that may not exist.

### Degrading without an LLM

If no LLM credentials are configured, `get_langchain_llm()` returns `None` and both steps
degrade rather than fail: naming passes the title through, and selection returns the first
result. Resolution keeps working; it just gets dumber. The chat agent, by contrast, requires
the LLM and says so plainly. That asymmetry is intentional: book lookup has a sensible non-AI
fallback, and intent routing does not.

### One row per volume

`books` has a `UNIQUE` constraint on `google_volume_id`, and `BookRepository.save` is an
upsert on it. Two readers who reach the same volume by different phrasings share one row, and
two who add it in the same moment both succeed. The insert used to follow a separate check,
so one of them would have lost their whole message.

---

## 8. The Agent Is a Routing Layer

**Files:** `app/chat/tools.py`, `app/routers/books.py`, `app/routers/reading.py`,
`app/services/`, `tests/test_adapter_equivalence.py`

The chat agent translates sentences into service calls, and results into sentences. It
decides *which* operation a message means; it does not decide *what that operation does*.
Every rule — how a percentage becomes a page count, what "already tracking" means, what
"undo" takes back, whether 500 pages fits in a 412-page book — belongs to the services.

The REST API exists to prove that. It is a second adapter over the same services, and
its routes are one or two lines each: resolve the book, call the operation, return the
result. If a route ever needs an `if`, a rule has leaked out of the service layer.

| Operation | REST | Chat tool | Service call |
|-----------|------|-----------|--------------|
| Search | `GET /books/search` | `search_books` | `BookService.search` |
| Track a book | `POST /books/track` | `start_tracking` | `ReadingService.start_tracking` |
| Log, correct or remove | `POST /reading/log` | `log_reading` | `ReadingService.log_reading` |
| Undo the last change | `DELETE /reading/last` | `undo_last_log` | `ReadingService.undo_last_log` |
| Progress | `GET /progress` | `show_progress` | `ReadingService.get_all_progress` |
| Totals, pace and finish dates | `GET /reading/stats` | `reading_stats` | `ReadingService.get_stats` |
| Suggest books | chat only | `recommend_books` | `BookService.find` |

### Why this needed a second adapter to hold

When the agent was the only caller, "tools contain no business logic" was a convention
with nothing enforcing it, and it had quietly eroded. An audit before adding REST found
eight rules living in `tools.py` or in the model itself:

- percentage-to-pages conversion, and the "unknown page count" rule
- "pages or a percentage is required" — checked as `if not pages`, so **setting progress
  to page 0 was impossible**
- which service method each of add / set / reduce / remove maps to
- what tracking means: a zero-page entry, idempotent, and never silently dropping pages
- precedence between a clicked volume id and a typed title — with no domain operation at
  all for "resolve this exact volume", which a stateless REST client needs
- search, which the tool reached by going *through* `BookService` to its client, because
  the service had no search operation
- translating repository `ValueError`s into messages — which over HTTP would have been
  `500`s
- **undo, which didn't exist.** *"Undo that"* worked by the model recalling the last
  amount and book from chat history and issuing a `reduce`. The business logic was
  running inside the LLM.

Each became a service operation. A boundary with a single client is only a convention;
a second client is what makes it a contract.

### One rule, one message, two renderings

Services raise domain exceptions — `BusinessLogicError`, `EntityNotFoundError`,
`BookResolutionError` — never `ValueError`. The REST layer maps them to status codes in one
place (`main.py`), and the agent turns them into replies in one place (`execute_tool`). So a
violated rule produces the same sentence through both doors, and the equivalence tests
assert exactly that, string for string.

Result types are shared too. `start_tracking` returns a `TrackingResult`, which REST
serialises as the response body and the agent renders as a card — the progress JSON
inside the agent's card is byte-for-byte the JSON the REST route returns.

### What deliberately stays in the agent

Anything that exists because the input is a conversation stays in the conversational
adapter:

- words like *"yesterday"* and *"last Friday"*, which become ISO dates; REST takes one directly
- the search results remembered in session metadata, and the volume ids in button
  payloads — conversation state a stateless client doesn't have
- the `basis` check, the number check, telling a correction from a new entry and choosing
  what to suggest, which exist because a *model* is on the other end rather than because of
  a rule about reading
- headers, cards, suggestions — presentation

The test for where something belongs: would a REST client need the same behaviour? If
yes, it's a rule and goes in a service. If it only makes sense because a model or a
chat transcript is involved, it stays in the adapter.

### How it's enforced

`tests/test_adapter_equivalence.py` runs each operation once through a REST route and
once through the corresponding tool, each against a fresh, identical set of in-memory
fakes. A thin spy around each service records which operations the *adapter* invoked —
calls a service makes to itself go through `self` and stay invisible, which is exactly
the boundary under test. The tests then assert the same calls, the same resulting
state, and the same result or error message.

---

## Composition Root

**File:** `app/core/dependencies.py`

All wiring of concrete implementations to interfaces happens in one place:

```python
def get_book_service(conn) -> BookService:
    return BookService(
        repo=BookRepository(conn),
        search_client=GoogleBooksClient(),
        intelligence=BookIntelligenceService(get_llm()),
    )
```

This is the only module that constructs the repositories, the Google Books client, the
LLM client (through `get_langchain_llm`), `BookIntelligenceService`, the email client
and the token service. Everything else receives them already built and talks in
abstractions.

`tests/test_architecture.py` enforces that. It walks the syntax tree of every module in
`app/` and fails if any module other than `dependencies.py` calls one of those
constructors. When the check was added it found three leaks: the WebSocket handshake
built its own `UserRepository`, `AuthService` defaulted its dependencies,
and `RouterAgent` fetched its own LLM client. Each now receives the dependency from the
composition root, and `AuthService` and `RouterAgent` no longer have defaults to fall
back on.

**What remains is softer:** the chat adapter (`tools.py`, `chat_service.py` and the
WebSocket handshake) calls provider functions such as `get_book_service` and `get_llm`
directly as factories, outside FastAPI's dependency system. It works — they are ordinary
functions — but those providers serve two roles at once, and the chat layer reaches into
the wiring instead of being handed its dependencies. The clean fix is to separate the
factory from the FastAPI provider and have the tool context carry pre-built services.

---

## Other Decisions Worth Naming

**SQLAlchemy Core rather than the ORM.** Every query here is a deliberate SELECT with an
explicit GROUP BY. Core gives composable, type-checked SQL without a session cache,
identity map, or lazy-loading — none of which this app wants, and all of which introduce
implicit queries that are hard to reason about under async. The trade is writing the
joins by hand. For a read pattern this specific, that is the better side of the trade.

**`init_db.sql` rather than migrations.** The container applies the schema every time it
starts, and the script only adds what is missing. That has carried every change to the live
database so far, all of them new tables and new columns. It can't change or drop a column,
and nothing records which version a database is on. The first change that needs either is
the time to move to Alembic.

**Audit rows are written in the request's transaction.** Registration and login write
their `audit_log` row through a repository on the same connection as the user write, so
the audit row commits with the new user or not at all. An earlier version published an
event to an in-process bus whose handler opened its own connection. It ran before the
registration committed, hit the foreign key to a user that wasn't visible yet, and the
bus swallowed the error, so no registration was ever audited. A queue earns its place
when a side effect has to survive the request failing; an audit row is the opposite case.
The response also waits for the commit (`scope="function"` in `core/dependencies.py`).
FastAPI's default is to respond first, which let a fast client present its new token
before the user it names existed.

**A chat turn is one transaction with one failure boundary.** The user message, any tool
writes, the session metadata and the assistant reply share one connection. Apart from
LLM calls, nothing below the chat router catches unexpected errors: if any step fails, the
turn rolls back and the router sends a BDUI error element, so the user never sees a reply
that wasn't saved. Expected failures — a book that can't be found, more pages
than the book has — are domain errors that the tools turn into ordinary replies. LLM
failures are handled where the call is made. Each agent call is retried once, and only
before anything has streamed: once text has reached the client, a retry would stream a
second, different answer after the first. The two resolution calls fall back instead
(§7).

**Demo messages are counted per browser.** Every demo is a new guest account, so a count per
guest meant that restarting the demo brought another 40 messages. The browser now keeps a
random ID from the server, and all its guests share one counter. The ID is used for nothing
but counting, so sending someone else's opens nothing. A private window gets around it.
Counting per IP address would be harder to fool, but an office or a mobile network shares
one address, and turning away a real visitor costs more than the messages do.

**JWT rather than server-side sessions.** Tokens carry `sub` and `exp` and nothing else,
so authenticating a request is a signature check plus one user lookup, with no session
store. The cost is that logout cannot invalidate a live token — seven days is a long
window for a leaked one. A production version wants shorter expiry plus refresh tokens,
or a revocation list.

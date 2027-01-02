import re
from uuid import NAMESPACE_URL, uuid5

from app.schemas.models import Book

_ROWS = """
Dune | Frank Herbert | 412 | science fiction desert politics
Dune Messiah | Frank Herbert | 336 | science fiction
Children of Dune | Frank Herbert | 408 | science fiction
The Hobbit | J.R.R. Tolkien | 292 | fantasy adventure
Atomic Habits | James Clear | 320 | habits productivity self-help
Stoicism | John Sellars | 232 | stoicism philosophy
What Is Stoicism? | Tanner Campbell | 122 | stoicism philosophy
Meditations | Marcus Aurelius | 256 | stoicism philosophy classics
A Guide to the Good Life | William B. Irvine | 336 | stoicism philosophy
The Fountainhead | Ayn Rand | 753 | fiction classics
Atlas Shrugged | Ayn Rand | 1168 | fiction classics
Anthem | Ayn Rand | 105 | fiction dystopia
Sapiens | Yuval Noah Harari | 443 | history anthropology
Homo Deus | Yuval Noah Harari | 450 | history future
Project Hail Mary | Andy Weir | 476 | science fiction space
The Martian | Andy Weir | 369 | science fiction space
Artemis | Andy Weir | 305 | science fiction moon
The Name of the Wind | Patrick Rothfuss | 662 | fantasy
Hyperion | Dan Simmons | 482 | science fiction
Foundation | Isaac Asimov | 255 | science fiction
The Left Hand of Darkness | Ursula K. Le Guin | 304 | science fiction
The Dispossessed | Ursula K. Le Guin | 387 | science fiction
A Wizard of Earthsea | Ursula K. Le Guin | 183 | fantasy short
The Tombs of Atuan | Ursula K. Le Guin | 180 | fantasy short
Children of Time | Adrian Tchaikovsky | 600 | science fiction
The Three-Body Problem | Cixin Liu | 400 | science fiction
Neuromancer | William Gibson | 271 | science fiction cyberpunk
Snow Crash | Neal Stephenson | 440 | science fiction cyberpunk
Ender's Game | Orson Scott Card | 324 | science fiction
The Fifth Season | N.K. Jemisin | 468 | fantasy science fiction
A Memory Called Empire | Arkady Martine | 462 | science fiction politics
Ancillary Justice | Ann Leckie | 416 | science fiction
Red Rising | Pierce Brown | 382 | science fiction
Leviathan Wakes | James S.A. Corey | 561 | science fiction space
The Moon Is a Harsh Mistress | Robert A. Heinlein | 382 | science fiction
Stranger in a Strange Land | Robert A. Heinlein | 408 | science fiction
Red Mars | Kim Stanley Robinson | 572 | science fiction
Fahrenheit 451 | Ray Bradbury | 194 | science fiction dystopia
1984 | George Orwell | 328 | dystopia classics
Brave New World | Aldous Huxley | 288 | dystopia classics
The Fellowship of the Ring | J.R.R. Tolkien | 423 | fantasy
The Silmarillion | J.R.R. Tolkien | 365 | fantasy
The Lord of the Rings | J.R.R. Tolkien | 1178 | fantasy
Mistborn | Brandon Sanderson | 541 | fantasy
The Final Empire | Brandon Sanderson | 541 | fantasy
The Way of Kings | Brandon Sanderson | 1007 | fantasy
Elantris | Brandon Sanderson | 592 | fantasy
The Emperor's Soul | Brandon Sanderson | 175 | fantasy short
The Lies of Locke Lamora | Scott Lynch | 499 | fantasy
Assassin's Apprentice | Robin Hobb | 435 | fantasy
The Eye of the World | Robert Jordan | 782 | fantasy
The Last Unicorn | Peter S. Beagle | 294 | fantasy short
The Princess Bride | William Goldman | 429 | fantasy adventure
Stardust | Neil Gaiman | 248 | fantasy short
Coraline | Neil Gaiman | 162 | fantasy short
The Ocean at the End of the Lane | Neil Gaiman | 181 | fantasy short
Neverwhere | Neil Gaiman | 370 | fantasy
American Gods | Neil Gaiman | 465 | fantasy
Good Omens | Terry Pratchett and Neil Gaiman | 383 | fantasy humour
The Colour of Magic | Terry Pratchett | 285 | fantasy humour
Guards! Guards! | Terry Pratchett | 376 | fantasy humour
Mort | Terry Pratchett | 272 | fantasy humour
Howl's Moving Castle | Diana Wynne Jones | 329 | fantasy
Piranesi | Susanna Clarke | 272 | fantasy
Jonathan Strange & Mr Norrell | Susanna Clarke | 782 | fantasy
The Goblin Emperor | Katherine Addison | 446 | fantasy
The Priory of the Orange Tree | Samantha Shannon | 827 | fantasy
Uprooted | Naomi Novik | 438 | fantasy
Spinning Silver | Naomi Novik | 466 | fantasy
The Golem and the Jinni | Helene Wecker | 486 | fantasy
The Lion, the Witch and the Wardrobe | C.S. Lewis | 206 | fantasy short
The Once and Future King | T.H. White | 677 | fantasy classics
Watership Down | Richard Adams | 478 | adventure classics
Treasure Island | Robert Louis Stevenson | 240 | adventure classics
The Tell-Tale Heart | Edgar Allan Poe | 18 | horror short classics
Eragon | Christopher Paolini | 509 | fantasy adventure
Redwall | Brian Jacques | 333 | fantasy adventure
The Golden Compass | Philip Pullman | 399 | fantasy adventure
Binti | Nnedi Okorafor | 96 | science fiction short
All Systems Red | Martha Wells | 144 | science fiction short
This Is How You Lose the Time War | Amal El-Mohtar | 209 | science fiction short
Exhalation | Ted Chiang | 350 | science fiction short stories
The Power of Habit | Charles Duhigg | 371 | habits productivity self-help
Tiny Habits | BJ Fogg | 306 | habits productivity self-help
Deep Work | Cal Newport | 296 | productivity self-help focus
Digital Minimalism | Cal Newport | 284 | productivity self-help focus
Essentialism | Greg McKeown | 260 | productivity self-help
Mindset | Carol S. Dweck | 276 | psychology self-help
Grit | Angela Duckworth | 333 | psychology self-help
The Willpower Instinct | Kelly McGonigal | 275 | habits psychology self-help
Good Habits, Bad Habits | Wendy Wood | 308 | habits psychology
Better Than Before | Gretchen Rubin | 298 | habits self-help
The 7 Habits of Highly Effective People | Stephen R. Covey | 381 | habits self-help
Make Time | Jake Knapp | 304 | productivity self-help
Four Thousand Weeks | Oliver Burkeman | 288 | productivity philosophy
Thinking, Fast and Slow | Daniel Kahneman | 499 | psychology
Drive | Daniel H. Pink | 242 | psychology
Flow | Mihaly Csikszentmihalyi | 303 | psychology
The Compound Effect | Darren Hardy | 208 | habits self-help
The Alchemist | Paulo Coelho | 208 | fiction philosophy
Man's Search for Meaning | Viktor E. Frankl | 184 | psychology philosophy
Educated | Tara Westover | 334 | memoir
Letters from a Stoic | Seneca | 254 | stoicism philosophy classics
Discourses and Selected Writings | Epictetus | 304 | stoicism philosophy classics
How to Be a Stoic | Massimo Pigliucci | 288 | stoicism philosophy
The Daily Stoic | Ryan Holiday | 416 | stoicism philosophy
The Obstacle Is the Way | Ryan Holiday | 224 | stoicism self-help
The Now Habit | Neil Fiore | 224 | habits productivity
The Book of Three | Lloyd Alexander | 224 | fantasy adventure
The Wind in the Willows | Kenneth Grahame | 224 | fantasy classics
The Shadow of the Torturer | Gene Wolfe | 303 | science fiction fantasy
A Psalm for the Wild-Built | Becky Chambers | 160 | science fiction short
The Long Way to a Small, Angry Planet | Becky Chambers | 443 | science fiction space
The Hitchhiker's Guide to the Galaxy | Douglas Adams | 224 | science fiction funny
Three Men in a Boat | Jerome K. Jerome | 185 | funny classics
The Old Man and the Sea | Ernest Hemingway | 127 | classics fiction short
The Lathe of Heaven | Ursula K. Le Guin | 184 | science fiction short
The Martian Chronicles | Ray Bradbury | 241 | science fiction short
Animal Farm | George Orwell | 140 | classics fiction short
A Gentleman in Moscow | Amor Towles | 462 | historical fiction
The Remains of the Day | Kazuo Ishiguro | 245 | fiction classics
Salt, Fat, Acid, Heat | Samin Nosrat | 462 | cooking
The Food Lab | J. Kenji López-Alt | 958 | cooking science
The Silk Roads | Peter Frankopan | 636 | history
The Guns of August | Barbara W. Tuchman | 511 | history war
SPQR | Mary Beard | 608 | history rome
Kindred | Octavia E. Butler | 287 | science fiction history
The Time Machine | H. G. Wells | 118 | science fiction classics short
Kitchen Confidential | Anthony Bourdain | 312 | memoir cooking
Animal Farm | George Orwell | 141 | classics fiction short
The Little Prince | Antoine de Saint-Exupéry | 96 | classics fiction short
Of Mice and Men | John Steinbeck | 107 | classics fiction short
The Stranger | Albert Camus | 123 | classics fiction philosophy short
The Metamorphosis | Franz Kafka | 100 | classics fiction short
The Problems of Philosophy | Bertrand Russell | 167 | philosophy
And Then There Were None | Agatha Christie | 272 | mystery classics
The Murder of Roger Ackroyd | Agatha Christie | 288 | mystery classics
The Hound of the Baskervilles | Arthur Conan Doyle | 256 | mystery classics
The Thursday Murder Club | Richard Osman | 382 | mystery funny
In the Woods | Tana French | 429 | mystery
The 7½ Deaths of Evelyn Hardcastle | Stuart Turton | 458 | mystery
The Guest List | Lucy Foley | 330 | mystery thriller
Gone Girl | Gillian Flynn | 415 | mystery thriller
The Silent Patient | Alex Michaelides | 336 | mystery thriller
The Girl with the Dragon Tattoo | Stieg Larsson | 465 | mystery thriller
The Snowman | Jo Nesbø | 383 | mystery thriller
Cosmos | Carl Sagan | 396 | space science
The Right Stuff | Tom Wolfe | 352 | space history
Packing for Mars | Mary Roach | 334 | space science funny
The Immortal Life of Henrietta Lacks | Rebecca Skloot | 381 | science biography
Giovanni's Room | James Baldwin | 159 | fiction classics
Never Let Me Go | Kazuo Ishiguro | 288 | fiction science
India After Gandhi | Ramachandra Guha | 900 | history india
India: A History | John Keay | 578 | history india
The Discovery of India | Jawaharlal Nehru | 595 | history india classics
The Wonder That Was India | A.L. Basham | 568 | history india
Early Indians | Tony Joseph | 272 | history india
The Girl on the Train | Paula Hawkins | 316 | mystery thriller
A Fire Upon the Deep | Vernor Vinge | 613 | science fiction space
It | Stephen King | 1488 | horror
Emma | Jane Austen | 474 | classics romance
Wings of Fire | Tui T. Sutherland | 304 | fantasy dragons
Wings of Fire | A. P. J. Abdul Kalam | 180 | memoir india
War and Peace By Leo Tolstoy | Leo Tolstoy | 2407 | classics
War and Peace | graf Leo Tolstoy | 1526 | classics
Becoming Indian | Pavan K. Varma | 282 | culture india
Becoming | Michelle Obama | 448 | memoir
""".strip()

_IGNORED = {"a", "an", "about", "and", "book", "books", "by", "in", "of", "on", "the"}


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.lower())) - _IGNORED


def _book(row: str) -> tuple[Book, set[str]]:
    title, author, pages, topics = (part.strip() for part in row.split("|"))
    volume_id = re.sub(r"\W+", "_", f"{title} {author}".lower()).strip("_")
    book = Book(
        id=uuid5(NAMESPACE_URL, volume_id),
        title=title,
        authors=author.split(" and "),
        page_count=int(pages),
        google_books_id=volume_id,
        categories=topics.split()[:1],
    )
    return book, _words(f"{title} {author} {topics}")


_INDEX = [_book(row) for row in _ROWS.splitlines()]
BOOKS = {book.title: book for book, _ in _INDEX}


class Catalogue:
    async def search_books(
        self,
        query: str,
        search_by: str | None = None,
        author: str | None = None,
        max_results: int = 10,
    ) -> list[Book]:
        wanted = _words(f"{query} {author or ''}")
        scored = [(len(wanted & words), book) for book, words in _INDEX]
        best = max((score for score, _ in scored), default=0)
        ranked = sorted(
            (item for item in scored if item[0] and item[0] >= best / 2),
            key=lambda item: -item[0],
        )
        return [book for _, book in ranked[:max_results]]

    async def get_volume(self, volume_id: str) -> Book | None:
        return next((b for b, _ in _INDEX if b.google_books_id == volume_id), None)

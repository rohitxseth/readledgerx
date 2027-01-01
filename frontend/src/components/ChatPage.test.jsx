import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import ChatPage from "./ChatPage";

const LOG_DUNE = {
  label: "I read 20 pages of Dune",
  action: "log_reading",
  payload: { book_title: "Dune", pages: 20 },
};

let socket;
let opening;

beforeEach(() => {
  Element.prototype.scrollIntoView = () => {};
  localStorage.setItem("token", "header.body.signature");
  vi.stubGlobal(
    "fetch",
    vi.fn(() => new Promise((resolve, reject) => {
      opening = { arrives: (chips) => resolve(Response.json(chips)), fails: reject };
    })),
  );
  vi.stubGlobal(
    "WebSocket",
    class {
      static OPEN = 1;
      readyState = 1;
      sent = [];
      constructor() {
        socket = this;
      }
      send(frame) {
        this.sent.push(JSON.parse(frame));
      }
      close() {}
    },
  );
  render(<ChatPage onLogout={() => {}} />);
  receive({ type: "auth_ok" });
});

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.unstubAllGlobals();
});

const BOOK = {
  type: "book_list",
  books: [{ title: "Hyperion", authors: ["Dan Simmons"], page_count: 482 }],
};

const text = (content) => ({ type: "text", content, style: "default" });

const done = (elements, suggestions = []) => ({
  type: "done",
  session_id: "s1",
  response: { elements },
  suggestions,
});

function receive(...frames) {
  act(() => {
    frames.forEach((frame) => socket.onmessage({ data: JSON.stringify(frame) }));
  });
}

function say(message) {
  fireEvent.change(screen.getByRole("textbox"), { target: { value: message } });
  fireEvent.click(screen.getByText("Send"));
}

function reply() {
  const parts = document.querySelectorAll(".message.assistant .bdui-composite > *");
  return [...parts].map((part) => part.textContent);
}

const chips = () =>
  [...document.querySelectorAll(".suggestion-chip")].map((chip) => chip.textContent);

const typing = () => document.querySelector(".bdui-text--typing");
const waiting = () => document.querySelector(".typing-indicator");

test("what they type while a reply is on its way is kept", () => {
  say("hi");
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "and Dune?" } });
  fireEvent.submit(screen.getByRole("textbox"));
  expect(socket.sent.filter((frame) => frame.type === "message")).toHaveLength(1);

  receive(done([text("Hello.")], ["Show my progress"]));
  fireEvent.click(screen.getByText("Show my progress"));
  expect(screen.getByRole("textbox").value).toBe("and Dune?");
});

test("the chat opens with suggestions picked for this reader", async () => {
  const [url, { headers }] = fetch.mock.calls[0];
  expect(url).toMatch(/\/chat\/suggestions$/);
  expect(headers.Authorization).toBe("Bearer header.body.signature");
  expect(screen.queryByText("What would you like to do?")).toBeNull();

  opening.arrives([LOG_DUNE, "Search books"]);
  expect(await screen.findByText("What would you like to do?")).toBeTruthy();
  expect(chips()).toEqual(["I read 20 pages of Dune", "Search books"]);

  fireEvent.click(screen.getByText("I read 20 pages of Dune"));
  expect(socket.sent.at(-1)).toEqual({
    type: "message",
    session_id: null,
    message: "I read 20 pages of Dune",
    action_data: { action: "log_reading", payload: LOG_DUNE.payload },
  });
});

test("general suggestions stand in when the reader's own can't be loaded", async () => {
  opening.fails(new TypeError("Failed to fetch"));
  expect(await screen.findByText("What would you like to do?")).toBeTruthy();
  expect(chips()).toEqual(["Show my progress", "What should I read next?", "Help"]);
});

test("opening suggestions that arrive late leave newer ones alone", async () => {
  say("hi");
  receive(done([text("Hello.")], ["Undo that"]));
  await act(async () => opening.arrives([LOG_DUNE]));
  expect(chips()).toEqual(["Undo that"]);
});

test("a reply is typed as it arrives", () => {
  say("how far am I?");
  expect(waiting()).toBeTruthy();

  receive({ type: "text_chunk", content: "You're on" });
  expect(reply()).toEqual(["You're on"]);
  expect(typing()).toBeTruthy();
  expect(waiting()).toBeNull();

  receive(
    { type: "text_chunk", content: " page 62." },
    done([text("You're on page 62.")]),
  );
  expect(reply()).toEqual(["You're on page 62."]);
  expect(typing()).toBeNull();
});

test("text and cards keep the order they arrive in", () => {
  say("what should I read next?");
  receive(
    { type: "element", element: { type: "progress", message: "Picking a book…" } },
    { type: "text_chunk", content: "Try *Hyperion*." },
  );
  expect(screen.queryByText("Picking a book…")).toBeNull();

  receive({ type: "element", element: BOOK });
  const before = reply();
  expect(before[0]).toBe("Try Hyperion.");
  expect(before[1]).toContain("482 pages");

  receive(done([text("Try *Hyperion*."), BOOK]));
  expect(reply()).toEqual(before);
});

test("a reply that starts over keeps its cards and drops its text", () => {
  say("find Hyperion");
  receive(
    { type: "element", element: BOOK },
    { type: "text_chunk", content: "It has about" },
    { type: "text_restart" },
  );
  expect(reply()).toHaveLength(1);
  expect(waiting()).toBeTruthy();

  receive({ type: "text_chunk", content: "It's 482 pages." });
  expect(reply()[1]).toBe("It's 482 pages.");
});

test("a suggestion chip can add the book itself", () => {
  const payload = { book_title: "Hyperion", google_books_id: "v1" };
  say("what should I read next?");
  receive(
    done(
      [text("Try *Hyperion*.")],
      [{ label: "Add to my books", action: "start_tracking", payload }, "Something shorter"],
    ),
  );

  fireEvent.click(screen.getByText("Add to my books"));
  expect(socket.sent.at(-1).action_data).toEqual({ action: "start_tracking", payload });
  expect(document.querySelectorAll(".message.user")[1].textContent).toBe("Add to my books");

  receive(done([text("Added.")], ["Something shorter"]));
  fireEvent.click(screen.getByText("Something shorter"));
  expect(socket.sent.at(-1)).toEqual({ type: "message", session_id: "s1", message: "Something shorter" });
});

test("a connection lost halfway ends the reply and frees the message box", () => {
  say("how far am I?");
  receive({ type: "text_chunk", content: "You're on" });
  act(() => socket.onclose());

  expect(reply()[1]).toContain("connection dropped");
  expect(typing()).toBeNull();

  receive({ type: "auth_ok" });
  expect(screen.getByRole("textbox").disabled).toBe(false);
});

test("the message box takes the cursor back after a reply, except on a touch screen", () => {
  const box = screen.getByRole("textbox");
  const chat = () => {
    box.blur();
    say("hi");
    receive(done([text("Hello.")]));
  };

  chat();
  expect(document.activeElement).toBe(box);

  vi.stubGlobal("matchMedia", () => ({ matches: true }));
  chat();
  expect(document.activeElement).not.toBe(box);
});

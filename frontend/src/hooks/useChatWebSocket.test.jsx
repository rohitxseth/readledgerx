import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import ChatPage from "../components/ChatPage";
import { CONNECT_TIMEOUT } from "../config/constants";

let sockets;
let onLogout;

beforeEach(() => {
  sockets = [];
  onLogout = vi.fn();
  Element.prototype.scrollIntoView = () => {};
  localStorage.setItem("token", "header.body.signature");
  vi.stubGlobal("fetch", () => new Promise(() => {}));
  vi.stubGlobal(
    "WebSocket",
    class {
      static OPEN = 1;
      readyState = 1;
      sent = [];
      constructor() {
        sockets.push(this);
      }
      send(frame) {
        this.sent.push(JSON.parse(frame));
      }
      close() {}
    },
  );
  render(<ChatPage onLogout={onLogout} />);
});

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const box = () => screen.getByRole("textbox");

function say(message) {
  fireEvent.change(box(), { target: { value: message } });
  fireEvent.click(screen.getByText("Send"));
}

function answerWith(...chunks) {
  const encoder = new TextEncoder();
  const body = new ReadableStream({
    start(controller) {
      chunks.forEach((chunk) => controller.enqueue(encoder.encode(chunk)));
      controller.close();
    },
  });
  const fetch = vi.fn(async () => new Response(body));
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

const event = (frame) => `data: ${JSON.stringify(frame)}\n\n`;

const DONE = {
  type: "done",
  session_id: "s1",
  response: { elements: [{ type: "text", content: "Hello, पाठक.", style: "default" }] },
  suggestions: ["Show my progress"],
};

test("a network that refuses the WebSocket gets its replies over web requests", async () => {
  expect(box().disabled).toBe(true);
  act(() => sockets[0].onclose());
  expect(box().disabled).toBe(false);

  const fetch = answerWith(event({ type: "text_chunk", content: "Hello" }), event(DONE));
  say("hi");
  expect(await screen.findByText("Hello, पाठक.")).toBeTruthy();
  expect(await screen.findByText("Show my progress")).toBeTruthy();

  const [url, { headers, body }] = fetch.mock.calls[0];
  expect(url).toMatch(/\/chat\/message$/);
  expect(headers.Authorization).toBe("Bearer header.body.signature");
  expect(JSON.parse(body)).toEqual({ session_id: null, message: "hi" });

  say("again");
  expect(JSON.parse(fetch.mock.calls[1][1].body).session_id).toBe("s1");
  expect(sockets.length).toBe(1);
});

test("a reply cut anywhere by the network is put back together", async () => {
  act(() => sockets[0].onclose());
  const bytes = new TextEncoder().encode(event(DONE));
  const pieces = [...bytes].map((byte) => new Uint8Array([byte]));
  const body = new ReadableStream({
    start(controller) {
      pieces.forEach((piece) => controller.enqueue(piece));
      controller.close();
    },
  });
  vi.stubGlobal("fetch", async () => new Response(body));
  say("hi");
  expect(await screen.findByText("Hello, पाठक.")).toBeTruthy();
});

test("a WebSocket that never answers is given up on", () => {
  cleanup();
  vi.useFakeTimers();
  sockets = [];
  render(<ChatPage onLogout={onLogout} />);
  act(() => vi.advanceTimersByTime(CONNECT_TIMEOUT - 1));
  expect(box().disabled).toBe(true);
  act(() => vi.advanceTimersByTime(1));
  expect(box().disabled).toBe(false);
});

test("a WebSocket that worked before is reconnected, not replaced", () => {
  act(() => sockets[0].onmessage({ data: JSON.stringify({ type: "auth_ok" }) }));
  const fetch = answerWith();
  say("hi");
  expect(sockets[0].sent).toEqual([{ type: "message", session_id: null, message: "hi" }]);

  act(() => sockets[0].onclose());
  expect(box().disabled).toBe(true);
  expect(screen.getByText(/connection dropped/)).toBeTruthy();
  expect(fetch).not.toHaveBeenCalled();
});

test.each([
  ["ends early", async () => new Response(event({ type: "text_chunk", content: "Hel" }))],
  ["fails", async () => new Response("bad gateway", { status: 502 })],
  ["never leaves", async () => Promise.reject(new TypeError("Failed to fetch"))],
])("a web request that %s is explained and can be retried", async (_, fetch) => {
  act(() => sockets[0].onclose());
  vi.stubGlobal("fetch", fetch);
  say("hi");
  expect(await screen.findByText(/connection dropped/)).toBeTruthy();
  expect(box().disabled).toBe(false);
});

test("an expired login ends the chat over web requests too", async () => {
  act(() => sockets[0].onclose());
  vi.stubGlobal(
    "fetch",
    async () =>
      new Response(JSON.stringify({ detail: "Invalid or expired token." }), { status: 401 }),
  );
  say("hi");
  await vi.waitFor(() => expect(onLogout).toHaveBeenCalled());
});

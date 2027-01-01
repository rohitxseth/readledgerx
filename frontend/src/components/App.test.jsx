import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import App from "./App";

let sockets;
let socket;

beforeEach(() => {
  sockets = 0;
  Element.prototype.scrollIntoView = () => {};
  vi.stubGlobal("fetch", async () => Response.json(["Show my progress"]));
  vi.stubGlobal(
    "WebSocket",
    class {
      static OPEN = 1;
      readyState = 1;
      constructor() {
        sockets++;
        socket = this;
      }
      send() {}
      close() {}
    },
  );
});

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.unstubAllGlobals();
});

function refreshDemo(minutesLeft) {
  const exp = Date.now() / 1000 + minutesLeft * 60;
  localStorage.setItem("token", `header.${btoa(JSON.stringify({ exp }))}.signature`);
  localStorage.setItem("demo", "true");
  render(<App />);
}

test("refreshing a running demo returns to the chat", () => {
  refreshDemo(1);
  expect(screen.getByText("Exit demo")).toBeTruthy();
  expect(sockets).toBe(1);
});

test("refreshing a demo that has ended returns to the landing page", () => {
  refreshDemo(-1);
  expect(screen.getByText("Try the demo")).toBeTruthy();
  expect(screen.getByRole("status").textContent).toBe(
    "Your demo has ended. Create a free account to track your own books.",
  );
  expect(sockets).toBe(0);
});

test("leaving a running demo says nothing about it ending", () => {
  refreshDemo(1);
  fireEvent.click(screen.getByText("Exit demo"));
  expect(screen.getByText("Try the demo")).toBeTruthy();
  expect(screen.queryByRole("status")).toBeNull();
});

test("a guest who runs out of messages is taken to the login box", async () => {
  const shown = vi.fn();
  refreshDemo(1);
  act(() => socket.onmessage({ data: JSON.stringify({ type: "auth_ok" }) }));
  fireEvent.click(await screen.findByText("Show my progress"));
  act(() =>
    socket.onmessage({
      data: JSON.stringify({
        type: "error",
        message: "That's all 40 demo messages.",
        element: {
          elements: [{ type: "text", content: "That's all 40 demo messages.", style: "error" }],
        },
        suggestions: [{ label: "Create account", action: "sign_up" }],
      }),
    }),
  );
  expect(screen.getByText("That's all 40 demo messages.")).toBeTruthy();
  expect(document.querySelectorAll(".suggestion-chip").length).toBe(1);

  Element.prototype.scrollIntoView = function () {
    shown(this.id);
  };
  fireEvent.click(screen.getByRole("button", { name: "Create account" }));
  expect(screen.getByLabelText("Email")).toBeTruthy();
  expect(shown).toHaveBeenCalledWith("account");
  expect(localStorage.getItem("token")).toBeNull();
});

test("a new reader is asked for a name, not sent back into an ended demo", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url) =>
      url.endsWith("/auth/code")
        ? new Response(null, { status: 204 })
        : new Response(JSON.stringify({ name_needed: true })),
    ),
  );
  refreshDemo(-1);
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "a@b.com" } });
  fireEvent.click(screen.getByRole("button", { name: "Email me a code" }));
  fireEvent.change(await screen.findByLabelText("6-digit code"), { target: { value: "123456" } });

  expect(await screen.findByLabelText("Name")).toBeTruthy();
  expect(sockets).toBe(0);
});

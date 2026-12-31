import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import App from "./App";

let sockets;

beforeEach(() => {
  sockets = 0;
  Element.prototype.scrollIntoView = () => {};
  vi.stubGlobal(
    "WebSocket",
    class {
      constructor() {
        sockets++;
      }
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
  expect(sockets).toBe(0);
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

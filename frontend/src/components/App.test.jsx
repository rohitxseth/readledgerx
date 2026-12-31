import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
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

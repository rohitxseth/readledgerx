import { afterEach, beforeEach, expect, test, vi } from "vitest";
import {
  demoHasEnded,
  getName,
  getToken,
  isDemo,
  logout,
  sendCode,
  startDemo,
  verifyCode,
} from "./auth";

function memoryStorage() {
  const items = new Map();
  return {
    getItem: (key) => items.get(key) ?? null,
    setItem: (key, value) => items.set(key, String(value)),
    removeItem: (key) => items.delete(key),
    clear: () => items.clear(),
  };
}

beforeEach(() => vi.stubGlobal("localStorage", memoryStorage()));
afterEach(() => vi.unstubAllGlobals());

function respondWith(status, body, contentType = "application/json") {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(body, { status, headers: { "Content-Type": contentType } })),
  );
}

test("a non-JSON error body shows a friendly message, not a parse error", async () => {
  respondWith(502, "<html>Bad Gateway</html>", "text/html");
  await expect(sendCode("a@b.com")).rejects.toThrow("Something went wrong. Please try again.");
});

test("an empty error body shows a friendly message", async () => {
  respondWith(500, "");
  await expect(sendCode("a@b.com")).rejects.toThrow("Something went wrong. Please try again.");
});

test("a string detail from the API is shown as-is", async () => {
  respondWith(401, JSON.stringify({ detail: "That code is wrong or has expired." }));
  await expect(verifyCode("a@b.com", "123456")).rejects.toThrow("That code is wrong or has expired.");
});

test("a validation error shows its first message without pydantic's prefix", async () => {
  respondWith(
    422,
    JSON.stringify({ detail: [{ loc: ["body", "email"], msg: "Value error, Email is not valid." }] }),
  );
  await expect(sendCode("a@b.com")).rejects.toThrow(/^Email is not valid\.$/);
});

test("a network failure says the server can't be reached", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
  await expect(sendCode("a@b.com")).rejects.toThrow("Can't reach the server");
});

test("a successful login stores the token and the name until logout", async () => {
  respondWith(200, JSON.stringify({ token: "t0k3n", user_email: "a@b.com", user_name: "Asha" }));
  await verifyCode("a@b.com", "123456");
  expect([getToken(), getName()]).toEqual(["t0k3n", "Asha"]);
  logout();
  expect([getToken(), getName()]).toEqual([null, null]);
});

test("nothing is stored while a name is still needed", async () => {
  localStorage.setItem("token", "ended demo");
  respondWith(200, JSON.stringify({ name_needed: true }));
  expect(await verifyCode("a@b.com", "123456")).toEqual({ name_needed: true });
  expect(getToken()).toBe("ended demo");
  expect(getName()).toBeNull();
});

test("the demo is remembered until the visitor signs in or logs out", async () => {
  const ok = JSON.stringify({ token: "guest", user_id: "u", user_email: "g", user_name: null });
  respondWith(201, ok);
  await startDemo();
  expect(isDemo()).toBe(true);
  expect(getName()).toBe("");

  respondWith(200, ok);
  await verifyCode("a@b.com", "123456");
  expect(isDemo()).toBe(false);

  respondWith(201, ok);
  await startDemo();
  logout();
  expect(isDemo()).toBe(false);
});

test("the next demo in this browser goes on with the same message count", async () => {
  respondWith(201, JSON.stringify({ token: "guest", user_name: null, browser_id: "b1" }));
  await startDemo();
  logout();
  await startDemo();
  const sent = fetch.mock.calls.map(([, { body }]) => JSON.parse(body));
  expect(sent).toEqual([{ browser_id: null }, { browser_id: "b1" }]);
});

test.each([
  [429, true],
  [502, false],
])("a demo refused with %i is a limit: %s", async (status, limit) => {
  respondWith(status, JSON.stringify({ detail: "No demo today." }));
  await expect(startDemo()).rejects.toMatchObject({ message: "No demo today.", limit });
});

function saveToken(minutesLeft) {
  const exp = Date.now() / 1000 + minutesLeft * 60;
  localStorage.setItem("token", `header.${btoa(JSON.stringify({ exp }))}.signature`);
}

test("a demo ends when its token runs out", () => {
  localStorage.setItem("demo", "true");
  saveToken(1);
  expect(demoHasEnded()).toBe(false);
  saveToken(-1);
  expect(demoHasEnded()).toBe(true);
});

test("an account's token is left for the server to judge", () => {
  saveToken(-1);
  expect(demoHasEnded()).toBe(false);
});

test("a demo token that can't be read is left for the server to judge", () => {
  localStorage.setItem("demo", "true");
  localStorage.setItem("token", "opaque");
  expect(demoHasEnded()).toBe(false);
});

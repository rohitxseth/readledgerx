import { afterEach, expect, test, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import LandingPage from "./LandingPage";

afterEach(cleanup);

test("the demo starts in one click, without the form", async () => {
  const onDemo = vi.fn(async () => {});
  render(<LandingPage onDemo={onDemo} />);
  fireEvent.click(screen.getByRole("button", { name: "Try the demo" }));
  expect(onDemo).toHaveBeenCalledOnce();
});

test("a full demo explains itself and can be retried", async () => {
  const onDemo = vi.fn().mockRejectedValue(new Error("The demo is full for today."));
  render(<LandingPage onDemo={onDemo} />);
  fireEvent.click(screen.getByRole("button", { name: "Try the demo" }));
  expect((await screen.findByRole("alert")).textContent).toBe("The demo is full for today.");
  expect(screen.getByRole("button", { name: "Try the demo" }).disabled).toBe(false);
});

test("a browser with no demo messages left is pointed to the login box", async () => {
  const text =
    "You've used all 40 demo messages for today. Create a free account to unlock 100 a day.";
  const onDemo = vi.fn().mockRejectedValue(Object.assign(new Error(text), { limit: true }));
  render(<LandingPage onDemo={onDemo} />);
  fireEvent.click(screen.getByRole("button", { name: "Try the demo" }));

  const notice = await screen.findByRole("alert");
  expect(notice.textContent).toBe(text);
  expect(notice.className).toBe("landing-notice");
  const link = screen.getByRole("link", { name: "Create a free account" });
  expect(link.getAttribute("href")).toBe("#account");
});

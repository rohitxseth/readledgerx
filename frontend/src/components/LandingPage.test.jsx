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

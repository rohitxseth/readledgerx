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

test("the form can't be autofilled until someone uses it", () => {
  render(<LandingPage />);
  const fields = [screen.getByLabelText("Email"), screen.getByLabelText("Password")];
  expect(fields.map((field) => field.readOnly)).toEqual([true, true]);

  fireEvent.pointerDown(fields[0]);
  expect(fields.map((field) => field.readOnly)).toEqual([false, false]);
});

test("reaching the form with the keyboard unlocks it too", () => {
  render(<LandingPage />);
  const email = screen.getByLabelText("Email");
  fireEvent.focus(email);
  expect(email.readOnly).toBe(false);
});

test("the eye shows and hides the password without submitting", () => {
  const onLogin = vi.fn();
  render(<LandingPage onLogin={onLogin} />);
  const password = screen.getByLabelText("Password");

  fireEvent.click(screen.getByRole("button", { name: "Show password" }));
  expect(password.type).toBe("text");
  fireEvent.click(screen.getByRole("button", { name: "Hide password" }));
  expect(password.type).toBe("password");
  expect(onLogin).not.toHaveBeenCalled();
});

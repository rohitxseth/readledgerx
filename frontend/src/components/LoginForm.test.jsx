import { afterEach, expect, test, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import LoginForm from "./LoginForm";

const EMAIL = "reader@example.com";

afterEach(cleanup);

function type(label, value) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}

async function openCodeStep(onVerify, onSendCode = vi.fn(async () => {})) {
  render(<LoginForm onSendCode={onSendCode} onVerify={onVerify} />);
  type("Email", EMAIL);
  fireEvent.click(screen.getByRole("button", { name: "Email me a code" }));
  await screen.findByLabelText("6-digit code");
  return onSendCode;
}

test("the email can't be autofilled until someone uses the form", () => {
  render(<LoginForm />);
  const email = screen.getByLabelText("Email");
  expect(email.readOnly).toBe(true);
  fireEvent.pointerDown(email);
  expect(email.readOnly).toBe(false);
});

test("reaching the form with the keyboard unlocks it too", () => {
  render(<LoginForm />);
  const email = screen.getByLabelText("Email");
  fireEvent.focus(email);
  expect(email.readOnly).toBe(false);
});

test("the sixth digit logs in, without pressing anything", async () => {
  const onVerify = vi.fn(async () => ({ token: "t" }));
  const onSendCode = await openCodeStep(onVerify);
  type("6-digit code", "04821");
  expect(onVerify).not.toHaveBeenCalled();
  type("6-digit code", "048213");

  expect(onSendCode.mock.calls).toEqual([[EMAIL]]);
  expect(onVerify.mock.calls).toEqual([[EMAIL, "048213", ""]]);
});

test("a pasted code can have spaces around or inside it", async () => {
  const onVerify = vi.fn(async () => ({ token: "t" }));
  await openCodeStep(onVerify);
  type("6-digit code", " 048 213 ");
  expect(onVerify).toHaveBeenCalledWith(EMAIL, "048213", "");
});

test("a wrong code says so and leaves the field empty for the next try", async () => {
  await openCodeStep(vi.fn().mockRejectedValue(new Error("That code is wrong.")));
  type("6-digit code", "111111");
  expect((await screen.findByRole("alert")).textContent).toBe("That code is wrong.");
  expect(screen.getByLabelText("6-digit code").value).toBe("");
});

test("a new reader gives a name and doesn't retype the code", async () => {
  const onVerify = vi
    .fn()
    .mockResolvedValueOnce({ name_needed: true })
    .mockResolvedValueOnce({ token: "t" });
  await openCodeStep(onVerify);
  type("6-digit code", "048213");
  await screen.findByLabelText("Name");
  type("Name", "Asha");
  fireEvent.click(screen.getByRole("button", { name: "Continue" }));
  expect(onVerify).toHaveBeenLastCalledWith(EMAIL, "048213", "Asha");
});

test("a code that expires during the name step can be replaced", async () => {
  const onVerify = vi
    .fn()
    .mockResolvedValueOnce({ name_needed: true })
    .mockRejectedValueOnce(new Error("That code has expired."))
    .mockResolvedValueOnce({ token: "t" });
  await openCodeStep(onVerify);
  type("6-digit code", "048213");
  await screen.findByLabelText("Name");
  type("Name", "Asha");
  fireEvent.click(screen.getByRole("button", { name: "Continue" }));

  expect((await screen.findByRole("alert")).textContent).toBe("That code has expired.");
  type("6-digit code", "555555");
  expect(onVerify).toHaveBeenLastCalledWith(EMAIL, "555555", "Asha");
});

test("a new code can be asked for, or another email used", async () => {
  const onSendCode = await openCodeStep(vi.fn());
  fireEvent.click(screen.getByRole("button", { name: "Send a new code" }));
  expect((await screen.findByRole("status")).textContent).toMatch(/on its way/);
  expect(onSendCode).toHaveBeenCalledTimes(2);

  fireEvent.click(screen.getByRole("button", { name: "Use another email" }));
  expect(screen.getByLabelText("Email").value).toBe(EMAIL);
});

test("a code that can't be sent keeps the email and explains why", async () => {
  render(<LoginForm onSendCode={vi.fn().mockRejectedValue(new Error("Try tomorrow."))} />);
  type("Email", EMAIL);
  fireEvent.click(screen.getByRole("button", { name: "Email me a code" }));
  expect((await screen.findByRole("alert")).textContent).toBe("Try tomorrow.");
  expect(screen.getByLabelText("Email").value).toBe(EMAIL);
});

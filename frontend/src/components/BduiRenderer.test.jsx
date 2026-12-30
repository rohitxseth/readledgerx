import { afterEach, expect, test, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import BduiRenderer from "./BduiRenderer";

afterEach(cleanup);

test("a button passes on its label, which becomes the user's message", () => {
  const onAction = vi.fn();
  const element = {
    type: "action_buttons",
    buttons: [{ label: "Log More Pages", action: "log_reading", payload: { book_title: "Dune" } }],
  };
  render(<BduiRenderer element={element} onAction={onAction} />);

  fireEvent.click(screen.getByText("Log More Pages"));

  expect(onAction).toHaveBeenCalledWith("log_reading", { book_title: "Dune" }, "Log More Pages");
});

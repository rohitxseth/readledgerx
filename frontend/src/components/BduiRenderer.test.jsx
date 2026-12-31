import { afterEach, expect, test } from "vitest";
import { cleanup, render } from "@testing-library/react";
import BduiRenderer from "./BduiRenderer";

afterEach(cleanup);

function rendered(content, typing) {
  const { container } = render(
    <BduiRenderer element={{ type: "text", content }} typing={typing} />,
  );
  return container.querySelector(".bdui-text");
}

test.each([
  ["Try *", "Try ", undefined],
  ["Try *The Left", "Try The Left", "The Left"],
  ["Try *The Left Hand of Darkness*.", "Try The Left Hand of Darkness.", "The Left Hand of Darkness"],
  ["*Dune* is **412 pa", "Dune is 412 pa", "Dune"],
])("%s never shows its asterisks while it is typed", (content, text, title) => {
  const reply = rendered(content, true);
  expect(reply.textContent).toBe(text);
  expect(reply.querySelector("em")?.textContent).toBe(title);
});

test("finished text is left as it was written", () => {
  expect(rendered("5 * 3", false).textContent).toBe("5 * 3");
});

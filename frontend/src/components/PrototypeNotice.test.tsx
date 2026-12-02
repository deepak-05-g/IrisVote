import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import PrototypeNotice from "./PrototypeNotice";

describe("prototype notice", () => {
  it("clearly identifies the prototype and its limitations", () => {
    const markup = renderToStaticMarkup(createElement(PrototypeNotice));

    expect(markup).toContain("Academic prototype only");
    expect(markup).toContain("not certified for elections");
    expect(markup).toContain("Biometric matching accuracy is not guaranteed");
  });
});

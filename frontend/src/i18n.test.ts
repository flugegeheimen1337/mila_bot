import { describe, expect, it } from "vitest";

import { i18nCopy } from "./i18n";

describe("languages", () => {
  it("gives English every Russian label", () => {
    expect(Object.keys(i18nCopy.en).sort()).toEqual(Object.keys(i18nCopy.ru).sort());
  });
});

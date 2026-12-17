import { describe, expect, it } from "vitest";

import { pickText } from "./text";

describe("pickText", () => {
  it("uses the English card when the interface is English", () => {
    expect(pickText("en", "Приживаемость пигмента", "Pigment retention")).toBe("Pigment retention");
  });

  it("keeps the Russian card when English is empty", () => {
    expect(pickText("en", "Приживаемость пигмента", "  ")).toBe("Приживаемость пигмента");
    expect(pickText("ru", "Приживаемость пигмента", "Pigment retention")).toBe("Приживаемость пигмента");
  });
});

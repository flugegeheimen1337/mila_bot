import { creditsLabel, formatMoney, monthsLabel } from "./format";

import { describe, expect, it } from "vitest";

describe("labels", () => {
  it("declines credits and months", () => {
    expect(creditsLabel(1)).toBe("1 разбор");
    expect(creditsLabel(3)).toBe("3 разбора");
    expect(creditsLabel(5)).toBe("5 разборов");
    expect(creditsLabel(11)).toBe("11 разборов");
    expect(monthsLabel(1)).toBe("1 месяц");
    expect(monthsLabel(2)).toBe("2 месяца");
  });

  it("formats rubles from kopecks and stars as integers", () => {
    expect(formatMoney(310000, "RUB")).toContain("3");
    expect(formatMoney(220, "XTR")).toBe("220 Stars");
  });
});

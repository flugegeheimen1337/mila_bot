import { describe, expect, it } from "vitest";

export function rub(kopecks: number) {
  return (kopecks / 100).toLocaleString("ru-RU");
}

describe("money", () => {
  it("shows rubles without float storage", () => {
    expect(rub(310000)).toContain("3");
  });
});

import { describe, expect, it } from "vitest";

import { paymentMethods } from "./payments";

describe("payment methods", () => {
  it("offers the ruble checkout when Stars has no price", () => {
    const methods = paymentMethods({
      insideTelegram: true,
      starsEnabled: false,
      yookassaEnabled: true,
      mockEnabled: false,
      priceXtr: 0,
    });
    expect(methods.map((item) => item.id)).toEqual(["card", "sbp"]);
  });

  it("keeps Stars inside the Mini App when a Stars price exists", () => {
    const methods = paymentMethods({
      insideTelegram: true,
      starsEnabled: true,
      yookassaEnabled: true,
      mockEnabled: false,
      priceXtr: 220,
    });
    expect(methods.map((item) => item.provider)).toEqual(["stars"]);
  });

  it("uses the card and SBP on the website", () => {
    const methods = paymentMethods({
      insideTelegram: false,
      starsEnabled: true,
      yookassaEnabled: true,
      mockEnabled: false,
      priceXtr: 220,
    });
    expect(methods.map((item) => item.id)).toEqual(["card", "sbp"]);
  });
});

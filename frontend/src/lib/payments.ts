export type PayMethod = {
  id: string;
  provider: "stars" | "yookassa" | "mock" | "payhot";
  method?: "bank_card" | "sbp" | "card" | "applepay" | "googlepay";
  label: string;
};

export function paymentMethods(input: {
  insideTelegram: boolean;
  starsEnabled: boolean;
  yookassaEnabled: boolean;
  payhotEnabled: boolean;
  mockEnabled: boolean;
  priceXtr: number;
}): PayMethod[] {
  const list: PayMethod[] = [];
  const stars = input.insideTelegram && input.starsEnabled && input.priceXtr > 0;
  if (stars) {
    list.push({ id: "stars", provider: "stars", label: "Telegram Stars" });
  }
  if (input.yookassaEnabled && !stars) {
    list.push({ id: "card", provider: "yookassa", method: "bank_card", label: "Банковская карта" });
    list.push({ id: "sbp", provider: "yookassa", method: "sbp", label: "СБП" });
  }
  if (input.payhotEnabled) {
    list.push({ id: "foreign", provider: "payhot", method: "card", label: "Зарубежная карта" });
    list.push({ id: "applepay", provider: "payhot", method: "applepay", label: "Apple Pay" });
    list.push({ id: "googlepay", provider: "payhot", method: "googlepay", label: "Google Pay" });
  }
  if (input.mockEnabled) {
    list.push({ id: "mock", provider: "mock", label: "Тестовая оплата" });
  }
  return list;
}

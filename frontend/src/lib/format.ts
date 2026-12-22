export function creditsLabel(count: number, lang: "ru" | "en" = "ru"): string {
  if (lang === "en") return `${count} ${Math.abs(count) === 1 ? "case" : "cases"}`;
  const n = Math.abs(count);
  const n10 = n % 10;
  const n100 = n % 100;
  let word = "разборов";
  if (n10 === 1 && n100 !== 11) word = "разбор";
  else if (n10 >= 2 && n10 <= 4 && (n100 < 12 || n100 > 14)) word = "разбора";
  return `${count} ${word}`;
}

export function monthsLabel(count: number, lang: "ru" | "en" = "ru"): string {
  if (lang === "en") return `${count} ${count === 1 ? "month" : "months"}`;
  const n10 = count % 10;
  const n100 = count % 100;
  let word = "месяцев";
  if (n10 === 1 && n100 !== 11) word = "месяц";
  else if (n10 >= 2 && n10 <= 4 && (n100 < 12 || n100 > 14)) word = "месяца";
  return `${count} ${word}`;
}

export function formatMoney(minor: number, currency: string): string {
  if (currency === "XTR") return `${minor} Stars`;
  if (currency === "EUR") {
    return new Intl.NumberFormat("ru-RU", {
      style: "currency",
      currency: "EUR",
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(minor / 100);
  }
  return new Intl.NumberFormat("ru-RU", {
    style: "currency",
    currency: "RUB",
    maximumFractionDigits: 0,
  }).format(minor / 100);
}

export function formatDate(iso: string | null | undefined, timeZone = "Europe/Moscow", lang: "ru" | "en" = "ru"): string {
  if (!iso) return "";
  return new Intl.DateTimeFormat(lang === "en" ? "en-GB" : "ru-RU", {
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone,
  }).format(new Date(iso));
}

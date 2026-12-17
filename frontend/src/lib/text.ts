export function pickText(lang: string, russian?: string | null, english?: string | null) {
  if (lang === "en" && english && english.trim()) return english;
  return russian || "";
}

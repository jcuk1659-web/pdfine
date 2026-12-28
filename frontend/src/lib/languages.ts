export type LanguageOption = {
  code: string;
  label: string;
  flag: string;
  result: string;
};

export const SOURCE_LANGUAGES: LanguageOption[] = [
  { code: "auto", label: "Авто", flag: "🌐", result: "исходный" },
  { code: "zh", label: "Китайский", flag: "🇨🇳", result: "китайский" },
  { code: "en", label: "Английский", flag: "🇬🇧", result: "английский" },
  { code: "de", label: "Немецкий", flag: "🇩🇪", result: "немецкий" },
  { code: "fr", label: "Французский", flag: "🇫🇷", result: "французский" },
  { code: "es", label: "Испанский", flag: "🇪🇸", result: "испанский" },
  { code: "ja", label: "Японский", flag: "🇯🇵", result: "японский" },
  { code: "uk", label: "Украинский", flag: "🇺🇦", result: "украинский" },
  { code: "kk", label: "Казахский", flag: "🇰🇿", result: "казахский" },
  { code: "ru", label: "Русский", flag: "🇷🇺", result: "русский" },
];

export const TARGET_LANGUAGES = SOURCE_LANGUAGES.filter((item) => item.code !== "auto");

export const PROFILES = [
  { id: "general", label: "Обычный" },
  { id: "legal", label: "Юридический" },
  { id: "technical", label: "Технический" },
  { id: "marketplace", label: "Маркетплейсы" },
] as const;

function pagesForm(count: number): "one" | "few" | "many" {
  const abs = Math.abs(count) % 100;
  const last = abs % 10;
  if (abs > 10 && abs < 20) return "many";
  if (last === 1) return "one";
  if (last >= 2 && last <= 4) return "few";
  return "many";
}

export function pagesWord(count: number): string {
  const form = pagesForm(count);
  if (form === "one") return "страница";
  if (form === "few") return "страницы";
  return "страниц";
}

export function pagesAccusative(count: number): string {
  const form = pagesForm(count);
  if (form === "one") return "страницу";
  if (form === "few") return "страницы";
  return "страниц";
}

export function pagesLeftPhrase(count: number): string {
  const form = pagesForm(count);
  const verb = form === "one" ? "Осталась" : form === "few" ? "Остались" : "Осталось";
  return `${verb} ${count} ${pagesWord(count)}`;
}

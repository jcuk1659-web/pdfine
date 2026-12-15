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
  { code: "ko", label: "Корейский", flag: "🇰🇷", result: "корейский" },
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

export function pagesWord(count: number): string {
  const abs = Math.abs(count) % 100;
  const last = abs % 10;
  if (abs > 10 && abs < 20) return "страниц";
  if (last === 1) return "страница";
  if (last >= 2 && last <= 4) return "страницы";
  return "страниц";
}

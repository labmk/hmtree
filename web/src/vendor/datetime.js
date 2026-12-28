// locale-check: formatter
// The one date/time formatter an app vendors (blocks/i18n.md, "Dates, times
// and weeks are European in every language"). The UI LANGUAGE picks the month
// names; it never picks the format: "en" alone formats as en-US
// (10/25/2026, 12:06:10 PM), so it is mapped to a day-first region here.
const REGION = { en: "en-GB", de: "de-DE", ru: "ru-RU", hy: "hy-AM", fr: "fr-FR" };

export const WEEK_START = 1; // Monday, ISO 8601: pass to every calendar/picker

export function formatLocale(lang) {
  const base = String(lang || "en").toLowerCase().split(/[-_]/)[0];
  return REGION[base] || "en-GB";
}

const fmt = (lang, opts) => new Intl.DateTimeFormat(formatLocale(lang), { hourCycle: "h23", ...opts });
const d = (v) => (v instanceof Date ? v : new Date(v));

// Locale data chooses translated names, not component order (hy-AM can be month-first).
const dateParts = (v, lang, month) => Object.fromEntries(
  fmt(lang, { day: month === "short" ? "numeric" : "2-digit", month, year: "numeric" })
    .formatToParts(d(v)).map(({ type, value }) => [type, value]));
// 25.10.2026
export const formatDate = (v, lang) => {
  const p = dateParts(v, lang, "2-digit");
  return `${p.day}.${p.month}.${p.year}`;
};
// 25 Oct 2026 / 25 окт. 2026
export const formatDateLong = (v, lang) => {
  const p = dateParts(v, lang, "short");
  return `${p.day} ${p.month} ${p.year}`;
};
// 14:05
export const formatTime = (v, lang) => fmt(lang, { hour: "2-digit", minute: "2-digit" }).format(d(v));
// 25.10.2026, 14:05
export const formatDateTime = (v, lang) => `${formatDate(v, lang)}, ${formatTime(v, lang)}`;
// Any other shape, still 24-hour and day-first: formatWith(v, lang, { weekday: "short" })
export const formatWith = (v, lang, opts) => fmt(lang, opts).format(d(v));

// Monday = 0 … Sunday = 6, for laying out a Monday-first week row.
export const weekdayIndex = (v) => (d(v).getDay() + 6) % 7;

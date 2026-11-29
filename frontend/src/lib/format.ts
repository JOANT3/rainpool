import type { Lang } from "./i18n";

const locale = (lang: Lang) => (lang === "ta" ? "ta-IN" : "en-IN");

export function inr(amount: number, lang: Lang = "en"): string {
  return new Intl.NumberFormat(locale(lang), { style: "currency", currency: "INR", maximumFractionDigits: 0 }).format(
    amount,
  );
}

export function num(value: number, digits = 0, lang: Lang = "en"): string {
  return new Intl.NumberFormat(locale(lang), { maximumFractionDigits: digits, minimumFractionDigits: digits }).format(
    value,
  );
}

export function pct(value: number, lang: Lang = "en"): string {
  return `${num(Math.round(value), 0, lang)}%`;
}

export function shortDay(iso: string, lang: Lang = "en"): string {
  return new Intl.DateTimeFormat(locale(lang), { weekday: "short" }).format(new Date(`${iso}T00:00:00`));
}

export function dayMonth(iso: string, lang: Lang = "en"): string {
  return new Intl.DateTimeFormat(locale(lang), { weekday: "long", day: "numeric", month: "short" }).format(
    new Date(`${iso}T00:00:00`),
  );
}

export function dateLong(iso: string, lang: Lang = "en"): string {
  return new Intl.DateTimeFormat(locale(lang), { day: "numeric", month: "long", year: "numeric" }).format(
    new Date(iso.length === 10 ? `${iso}T00:00:00` : iso),
  );
}

export function timeShort(d: Date | number, lang: Lang = "en"): string {
  return new Intl.DateTimeFormat(locale(lang), { hour: "numeric", minute: "2-digit" }).format(d);
}

export function shortHash(h: string | null | undefined, keep = 6): string {
  if (!h) return "";
  const s = h.startsWith("0x") ? h : `0x${h}`;
  return `${s.slice(0, 2 + keep)}…${s.slice(-keep)}`;
}

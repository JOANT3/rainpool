import { Bell, CloudRain, Coins, House, ShieldCheck, SlidersHorizontal } from "@phosphor-icons/react";
import { useEffect, useRef, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { useI18n, type Key, type Lang } from "../lib/i18n";

const NAV: { to: string; key: Key; Icon: typeof House }[] = [
  { to: "/", key: "navHome", Icon: House },
  { to: "/alerts", key: "navAlerts", Icon: Bell },
  { to: "/policy", key: "navCover", Icon: ShieldCheck },
  { to: "/payouts", key: "navPayouts", Icon: Coins },
  { to: "/demo", key: "navDemo", Icon: SlidersHorizontal },
];

function LanguageToggle() {
  const { lang, setLang, t } = useI18n();
  const opts: { v: Lang; label: string }[] = [
    { v: "en", label: "EN" },
    { v: "ta", label: "தமிழ்" },
  ];
  return (
    <div role="group" aria-label={t("langLabel")} className="flex rounded-xl border border-line bg-surface p-1">
      {opts.map((o) => (
        <button
          key={o.v}
          type="button"
          lang={o.v}
          aria-pressed={lang === o.v}
          onClick={() => setLang(o.v)}
          className={`min-h-10 min-w-12 cursor-pointer rounded-lg px-3 text-sm font-semibold transition-colors ${
            lang === o.v ? "bg-primary text-on-primary" : "text-ink hover:bg-primary-soft/60"
          }`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function LegalFooter() {
  const { t } = useI18n();
  return (
    <footer className="mx-auto max-w-md px-4 pb-4 pt-2 text-center text-sm text-muted">
      <p className="font-semibold">{t("legal")}</p>
    </footer>
  );
}

export function Layout({ children }: { children: ReactNode }) {
  const { t } = useI18n();
  const mainRef = useRef<HTMLElement>(null);
  const { pathname } = useLocation();

  // Move focus to the page on navigation (screen readers) and start at the top.
  useEffect(() => {
    window.scrollTo(0, 0);
    mainRef.current?.focus({ preventScroll: true });
  }, [pathname]);

  return (
    <div className="min-h-dvh pb-[calc(5.5rem+env(safe-area-inset-bottom))]">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:left-2 focus:top-2 focus:z-50 focus:rounded-lg focus:bg-surface focus:p-3"
      >
        Skip to content
      </a>
      <header className="sticky top-0 z-20 border-b border-line/70 bg-bg/95 pt-[env(safe-area-inset-top)] backdrop-blur">
        <div className="mx-auto flex max-w-md items-center justify-between gap-3 px-4 py-2">
          <div className="flex items-center gap-2">
            <span className="grid h-10 w-10 place-items-center rounded-xl bg-primary text-on-primary">
              <CloudRain weight="fill" aria-hidden className="h-6 w-6" />
            </span>
            <span className="text-xl font-bold tracking-tight">{t("appName")}</span>
          </div>
          <LanguageToggle />
        </div>
      </header>

      <main id="main" ref={mainRef} tabIndex={-1} className="mx-auto max-w-md space-y-4 px-4 py-4 outline-none">
        {children}
      </main>
      <LegalFooter />

      <nav
        aria-label="Main"
        className="fixed inset-x-0 bottom-0 z-30 border-t border-line bg-surface pb-[env(safe-area-inset-bottom)]"
      >
        <ul className="mx-auto grid max-w-md grid-cols-5">
          {NAV.map(({ to, key, Icon }) => (
            <li key={to}>
              <NavLink
                to={to}
                end={to === "/"}
                className={({ isActive }) =>
                  `flex min-h-16 cursor-pointer flex-col items-center justify-center gap-0.5 px-1 text-xs font-semibold transition-colors ${
                    isActive ? "text-primary" : "text-muted hover:text-ink"
                  }`
                }
              >
                {({ isActive }) => (
                  <>
                    <span
                      className={`grid h-8 w-12 place-items-center rounded-full transition-colors ${
                        isActive ? "bg-primary-soft" : ""
                      }`}
                    >
                      <Icon weight={isActive ? "fill" : "regular"} aria-hidden className="h-6 w-6" />
                    </span>
                    <span className="leading-tight">{t(key)}</span>
                  </>
                )}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
    </div>
  );
}

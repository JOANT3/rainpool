import { CheckCircle, Info, GlobeHemisphereEast, Warning, WarningOctagon, WifiSlash } from "@phosphor-icons/react";
import type { ReactNode } from "react";
import type { Level } from "../lib/api";
import { useI18n } from "../lib/i18n";

export function Card({ children, className = "", as: As = "section", ...rest }: {
  children: ReactNode;
  className?: string;
  as?: "section" | "div" | "article";
  "aria-labelledby"?: string;
}) {
  return (
    <As className={`card ${className}`} {...rest}>
      {children}
    </As>
  );
}

export function CardTitle({ id, children, icon }: { id?: string; children: ReactNode; icon?: ReactNode }) {
  return (
    <h2 id={id} className="mb-3 flex items-center gap-2 text-lg font-semibold">
      {icon}
      {children}
    </h2>
  );
}

const LEVEL_STYLE: Record<Level, { box: string; Icon: typeof CheckCircle }> = {
  green: { box: "bg-safe-soft text-safe", Icon: CheckCircle },
  amber: { box: "bg-watch-soft text-watch", Icon: Warning },
  red: { box: "bg-danger-soft text-danger", Icon: WarningOctagon },
};

/** Risk level as icon + words + colour (never colour alone). */
export function LevelPill({ level, size = "md" }: { level: Level; size?: "md" | "lg" }) {
  const { t } = useI18n();
  const { box, Icon } = LEVEL_STYLE[level];
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full font-semibold ${box} ${
        size === "lg" ? "px-4 py-1.5 text-lg" : "px-3 py-1 text-sm"
      }`}
    >
      <Icon weight="fill" aria-hidden className={size === "lg" ? "h-6 w-6" : "h-4 w-4"} />
      {t(`level_${level}`)}
    </span>
  );
}

export type Tone = "safe" | "watch" | "danger" | "neutral";
const TONE: Record<Tone, string> = {
  safe: "bg-safe-soft text-safe",
  watch: "bg-watch-soft text-watch",
  danger: "bg-danger-soft text-danger",
  neutral: "bg-bg text-muted border border-line",
};

export function Pill({ tone, icon, children }: { tone: Tone; icon?: ReactNode; children: ReactNode }) {
  return (
    <span className={`inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full px-3 py-1 text-sm font-semibold ${TONE[tone]}`}>
      {icon}
      {children}
    </span>
  );
}

/** Spec rule: satellite (and demo weather) data is labelled "simulated". */
export function SimulatedTag({ label }: { label?: string }) {
  return (
    <span className="inline-flex items-center gap-1 rounded-md border border-dashed border-line px-2 py-0.5 text-xs font-semibold uppercase tracking-wide text-muted">
      <GlobeHemisphereEast aria-hidden className="h-3.5 w-3.5" />
      {label ?? "simulated"}
    </span>
  );
}

export function Notice({ children, tone = "neutral" }: { children: ReactNode; tone?: Tone }) {
  return (
    <p className={`flex items-start gap-2 rounded-xl px-3 py-2 text-sm ${TONE[tone]}`}>
      <Info aria-hidden className="mt-0.5 h-4 w-4 shrink-0" />
      <span>{children}</span>
    </p>
  );
}

export function ErrorState({ onRetry, message }: { onRetry?: () => void; message?: string }) {
  const { t } = useI18n();
  return (
    <Card className="text-center" as="div">
      <WifiSlash aria-hidden className="mx-auto mb-2 h-10 w-10 text-muted" />
      <p className="mb-3" role="alert">
        {message ?? t("cantReach")}
      </p>
      {onRetry && (
        <button type="button" className="btn-primary" onClick={onRetry}>
          {t("retry")}
        </button>
      )}
    </Card>
  );
}

export function Skeleton({ className = "h-24" }: { className?: string }) {
  return <div className={`animate-pulse rounded-card bg-line/50 ${className}`} aria-hidden />;
}

export function Stat({ label, value, unit, icon }: { label: string; value: ReactNode; unit?: string; icon?: ReactNode }) {
  return (
    <div className="rounded-xl bg-bg p-3">
      <div className="flex items-center gap-1.5 text-sm text-muted">
        {icon}
        {label}
      </div>
      <div className="num mt-1 text-2xl font-bold leading-tight">
        {value}
        {unit && <span className="ml-1 text-base font-semibold text-muted">{unit}</span>}
      </div>
    </div>
  );
}

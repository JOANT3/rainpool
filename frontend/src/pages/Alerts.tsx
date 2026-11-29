import { Bell, CheckCircle, Warning, WarningOctagon } from "@phosphor-icons/react";
import { ForecastChart } from "../components/ForecastChart";
import { Card, CardTitle, ErrorState, Notice, SimulatedTag, Skeleton } from "../components/ui";
import { ApiError, api, type Forecast } from "../lib/api";
import { dayMonth, pct } from "../lib/format";
import { useI18n, type Key } from "../lib/i18n";
import { usePoll } from "../lib/usePoll";

async function load(): Promise<Forecast | null> {
  return api.forecast().catch((e) => {
    if (e instanceof ApiError && e.status === 409) return null; // no readings yet
    throw e;
  });
}

/** The alert message for the coming week, chosen from the forecast peak. */
export function alertKey(f: Forecast): { key: Key; tone: "safe" | "watch" | "danger" } {
  const peak = f.peak;
  if (!peak || peak.level === "green") return { key: "alertNone", tone: "safe" };
  if (peak.level === "amber") return { key: "alertSome", tone: "watch" };
  return { key: peak.flood >= peak.drought ? "alertFloodHigh" : "alertDroughtHigh", tone: "danger" };
}

const TONE = {
  safe: { box: "bg-safe-soft text-safe", Icon: CheckCircle },
  watch: { box: "bg-watch-soft text-watch", Icon: Warning },
  danger: { box: "bg-danger-soft text-danger", Icon: WarningOctagon },
};

export function Alerts() {
  const { t, lang } = useI18n();
  const { data, error, loading, refresh } = usePoll(load, 10000);

  if (loading && data === null && !error) return <Skeleton className="h-80" />;
  if (error && !data) return <ErrorState onRetry={refresh} />;

  return (
    <>
      <h1 className="flex items-center gap-2 text-2xl font-bold">
        <Bell aria-hidden className="h-7 w-7 text-primary" />
        {t("navAlerts")}
      </h1>
      {!data ? (
        <Notice>{t("noReadings")}</Notice>
      ) : (
        <>
          {(() => {
            const { key, tone } = alertKey(data);
            const { box, Icon } = TONE[tone];
            return (
              <div role="status" className={`flex items-start gap-3 rounded-card p-4 ${box}`}>
                <Icon weight="fill" aria-hidden className="mt-0.5 h-8 w-8 shrink-0" />
                <div>
                  <p className="text-lg font-bold leading-snug">{t(key)}</p>
                  {data.peak && data.peak.level !== "green" && (
                    <p className="mt-1 font-semibold">
                      {data.peak.day === 1
                        ? t("peakToday", { pct: pct(data.peak.overall, lang) })
                        : t("peakOn", { day: dayMonth(data.peak.date, lang), pct: pct(data.peak.overall, lang) })}
                    </p>
                  )}
                </div>
              </div>
            );
          })()}

          <Card aria-labelledby="fc-h">
            <CardTitle id="fc-h">{t("next7")}</CardTitle>
            <ForecastChart days={data.days} />
            <p className="mt-3 flex flex-wrap items-center gap-2 text-xs text-muted">
              {t("forecastSource", { source: data.weather.source })}
              {data.weather.simulated && <SimulatedTag />}
            </p>
          </Card>
        </>
      )}
    </>
  );
}

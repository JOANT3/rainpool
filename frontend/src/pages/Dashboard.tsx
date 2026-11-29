import {
  Bell,
  Coins,
  Drop,
  Plant,
  ShieldCheck,
  Thermometer,
  Waves,
} from "@phosphor-icons/react";
import { Link } from "react-router-dom";
import { EvidenceBars } from "../components/EvidenceBars";
import { RiskGauge } from "../components/RiskGauge";
import { SensorChart } from "../components/SensorChart";
import { TrustBadge } from "../components/TrustBadge";
import { Card, CardTitle, ErrorState, LevelPill, Notice, SimulatedTag, Skeleton, Stat } from "../components/ui";
import { ApiError, api, type Farm, type RainEvent, type Reading, type Risk, type Verification } from "../lib/api";
import { inr, num, pct, timeShort } from "../lib/format";
import { useI18n, type Key } from "../lib/i18n";
import { usePoll } from "../lib/usePoll";
import { EventRow } from "./parts";

interface Snapshot {
  farm: Farm;
  risk: Risk | null;
  verification: Verification;
  readings: Reading[];
  events: RainEvent[];
}

async function load(): Promise<Snapshot> {
  const [farm, verification, readings, events] = await Promise.all([
    api.farm(),
    api.verification(),
    api.readings(24),
    api.events(),
  ]);
  // /risk answers 409 until the first reading arrives: that is "no data yet", not an error.
  const risk = await api.risk().catch((e) => {
    if (e instanceof ApiError && e.status === 409) return null;
    throw e;
  });
  return { farm, risk, verification, readings: readings.readings, events: events.events };
}

export function Dashboard() {
  const { t, tx, lang } = useI18n();
  const { data, error, loading, updatedAt, refresh } = usePoll(load, 5000);

  if (loading && !data) {
    return (
      <>
        <Skeleton className="h-28" />
        <Skeleton className="h-64" />
        <Skeleton className="h-48" />
      </>
    );
  }
  if (!data) return <ErrorState onRetry={refresh} />;

  const { farm, risk, verification, readings, events } = data;
  const r = farm.latest_reading;
  const top = risk ? Math.max(risk.flood, risk.drought) : 0;

  return (
    <>
      {error != null && <Notice tone="watch">{t("cantReach")}</Notice>}

      <Card aria-labelledby="farm-h">
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="text-sm text-muted">{t("myFarm")}</p>
            <h1 id="farm-h" className="text-2xl font-bold">
              {tx(`crop_${farm.crop}`, farm.crop)}
            </h1>
            <p className="text-muted">
              {tx(`stage_${farm.stage}`, farm.stage)} · {num(farm.acres, 0, lang)} {t("acres")} · {farm.region}
            </p>
          </div>
          <TrustBadge v={verification} />
        </div>
      </Card>

      {!risk || !r ? (
        <Notice>{t("noReadings")}</Notice>
      ) : (
        <>
          <Card aria-labelledby="risk-h">
            <CardTitle id="risk-h">{t("riskToday")}</CardTitle>
            <RiskGauge score={top} level={risk.level} />
            <div className="mt-3 flex flex-col items-center gap-1 text-center">
              <LevelPill level={risk.level} size="lg" />
              <p className="text-muted">{t(`levelHint_${risk.level}` as Key)}</p>
            </div>
            <div className="mt-4 grid grid-cols-3 gap-2">
              <Stat label={t("flood")} value={pct(risk.flood, lang)} icon={<Waves aria-hidden className="h-4 w-4" />} />
              <Stat label={t("drought")} value={pct(risk.drought, lang)} icon={<Drop aria-hidden className="h-4 w-4" />} />
              <Stat label={t("cropStress")} value={pct(risk.crop_stress, lang)} icon={<Plant aria-hidden className="h-4 w-4" />} />
            </div>
            <details className="mt-4 rounded-xl bg-bg p-3">
              <summary className="cursor-pointer font-semibold">{t("evidenceTitle")}</summary>
              <div className="mt-3">
                <EvidenceBars evidence={risk.evidence[risk.primary]} />
                <p className="mt-3 text-xs text-muted">{risk.notice}</p>
              </div>
            </details>
          </Card>

          <Card aria-labelledby="sensor-h">
            <div className="mb-3 flex items-center justify-between gap-2">
              <CardTitle id="sensor-h">{t("sensorNow")}</CardTitle>
              {updatedAt && <span className="text-xs text-muted">{t("updated", { time: timeShort(updatedAt, lang) })}</span>}
            </div>
            <div className="grid grid-cols-2 gap-2">
              <Stat label={t("rain24h")} value={num(r.rain_mm_24h, 0, lang)} unit="mm" icon={<Drop aria-hidden className="h-4 w-4" />} />
              <Stat label={t("water")} value={num(r.water_level_cm, 1, lang)} unit="cm" icon={<Waves aria-hidden className="h-4 w-4" />} />
              <Stat label={t("soil")} value={num(r.soil_moisture_pct, 0, lang)} unit="%" icon={<Plant aria-hidden className="h-4 w-4" />} />
              <Stat label={t("temp")} value={num(r.temp_c, 1, lang)} unit="°C" icon={<Thermometer aria-hidden className="h-4 w-4" />} />
            </div>
            <div className="mt-4">
              <p className="mb-1 text-sm font-semibold text-muted">
                {t("water")} · {t("last24h")}
              </p>
              <SensorChart readings={readings} metric="water_level_cm" label={t("water")} />
            </div>
            <p className="mt-2 flex items-center gap-2 text-xs text-muted">
              NDVI {num(risk.satellite.ndvi, 2, lang)} / {num(risk.satellite.ndvi_baseline, 2, lang)} <SimulatedTag />
            </p>
          </Card>
        </>
      )}

      {farm.coverage_inr != null && (
        <Card aria-labelledby="cover-h">
          <CardTitle id="cover-h" icon={<ShieldCheck weight="fill" aria-hidden className="h-6 w-6 text-primary" />}>
            {t("coverage")}
          </CardTitle>
          <p className="num text-3xl font-bold">{inr(farm.coverage_inr, lang)}</p>
          <p className="text-muted">{t("coverageLine", { amount: inr(farm.coverage_inr, lang) })}</p>
        </Card>
      )}

      <nav aria-label="Shortcuts" className="grid grid-cols-3 gap-2">
        {[
          { to: "/alerts", key: "seeAlerts" as Key, Icon: Bell },
          { to: "/policy", key: "seeCover" as Key, Icon: ShieldCheck },
          { to: "/payouts", key: "seePayouts" as Key, Icon: Coins },
        ].map(({ to, key, Icon }) => (
          <Link key={to} to={to} className="btn-quiet min-h-16 flex-col gap-1 text-sm">
            <Icon aria-hidden className="h-6 w-6 text-primary" />
            {t(key)}
          </Link>
        ))}
      </nav>

      <Card aria-labelledby="events-h">
        <CardTitle id="events-h">{t("events")}</CardTitle>
        {events.length === 0 ? (
          <p className="text-muted">{t("noEvents")}</p>
        ) : (
          <ul className="-mx-1 divide-y divide-line">
            {events.slice(0, 5).map((e) => (
              <li key={e.event_id}>
                <EventRow e={e} />
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  );
}

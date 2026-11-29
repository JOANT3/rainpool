import { Drop, ShieldCheck, Waves } from "@phosphor-icons/react";
import { Card, CardTitle, ErrorState, Notice, Skeleton } from "../components/ui";
import { api } from "../lib/api";
import { dateLong, inr, num } from "../lib/format";
import { useI18n, type Key } from "../lib/i18n";
import { usePoll } from "../lib/usePoll";

export function Policy() {
  const { t, lang } = useI18n();
  const { data: p, error, refresh } = usePoll(api.policy, 30000);

  if (!p && error) return <ErrorState onRetry={refresh} />;
  if (!p) return <Skeleton className="h-96" />;

  const tiers = (["moderate", "severe", "extreme"] as const).map((k) => ({
    k,
    share: p.tiers[k],
    rain: p.tier_rules.flood?.[k]?.rain_24h_mm,
  }));

  return (
    <>
      <h1 className="flex items-center gap-2 text-2xl font-bold">
        <ShieldCheck aria-hidden className="h-7 w-7 text-primary" />
        {t("yourCover")}
      </h1>

      <Card>
        <p className="text-sm text-muted">{t("coverAmount")}</p>
        <p className="num text-4xl font-bold">{inr(p.coverage_inr, lang)}</p>
        <p className="mt-1 text-muted">
          {t("season", { from: dateLong(p.active_from, lang), to: dateLong(p.active_to, lang) })}
        </p>
      </Card>

      <Card aria-labelledby="flood-h">
        <CardTitle id="flood-h" icon={<Waves aria-hidden className="h-6 w-6 text-primary" />}>
          {t("whenFlood")}
        </CardTitle>
        <p className="text-lg leading-relaxed">
          {t("floodRule", {
            rain: num(p.flood.rain_24h_mm, 0, lang),
            level: num(p.flood.water_level_cm, 0, lang),
            hours: num(p.flood.duration_hours, 0, lang),
          })}
        </p>
      </Card>

      <Card aria-labelledby="drought-h">
        <CardTitle id="drought-h" icon={<Drop aria-hidden className="h-6 w-6 text-primary" />}>
          {t("whenDrought")}
        </CardTitle>
        <p className="text-lg leading-relaxed">
          {t("droughtRule", { days: num(p.drought.dry_days, 0, lang), soil: num(p.drought.soil_moisture_pct_below, 0, lang) })}
        </p>
      </Card>

      <Card aria-labelledby="tiers-h">
        <CardTitle id="tiers-h">{t("howMuch")}</CardTitle>
        <ul className="space-y-2">
          {tiers.map(({ k, share, rain }) => (
            <li key={k} className="flex items-center justify-between gap-3 rounded-xl bg-bg p-3">
              <div>
                <p className="font-semibold">{t(`tier_${k}` as Key)}</p>
                {rain != null && <p className="text-sm text-muted">{t("tierRain", { mm: num(rain, 0, lang) })}</p>}
              </div>
              <div className="text-right">
                <p className="num text-xl font-bold">{inr(p.coverage_inr * share, lang)}</p>
                <p className="num text-sm text-muted">{num(share * 100, 0, lang)}%</p>
              </div>
            </li>
          ))}
        </ul>
      </Card>

      <Notice tone="safe">{t("rulesDecide")}</Notice>
      <p className="text-center text-xs text-muted">{t("placeholderNote")}</p>
    </>
  );
}

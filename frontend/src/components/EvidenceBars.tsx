import { Drop, CloudRain, Plant, GlobeHemisphereEast, Waves } from "@phosphor-icons/react";
import type { Evidence } from "../lib/api";
import { pct } from "../lib/format";
import { useI18n, type Key } from "../lib/i18n";
import { SimulatedTag } from "./ui";

const SOURCES: { key: keyof Evidence; Icon: typeof Drop }[] = [
  { key: "iot", Icon: Drop },
  { key: "water_level", Icon: Waves },
  { key: "soil", Icon: Plant },
  { key: "weather", Icon: CloudRain },
  { key: "satellite", Icon: GlobeHemisphereEast },
];

/**
 * How strongly each source supports the event (0..1): the "AI Confidence
 * Layer" from the spec, in plain words. Missing data is shown as "no data",
 * never as zero.
 */
export function EvidenceBars({ evidence }: { evidence: Partial<Evidence> }) {
  const { t, lang } = useI18n();
  return (
    <ul className="space-y-3">
      {SOURCES.map(({ key, Icon }) => {
        const v = evidence[key];
        const label = t(`src_${key}` as Key);
        const strong = v != null && v >= 0.75;
        return (
          <li key={key}>
            <div className="mb-1 flex items-center justify-between gap-2 text-sm">
              <span className="flex items-center gap-1.5 font-semibold">
                <Icon aria-hidden className="h-5 w-5 text-muted" />
                {label}
                {key === "satellite" && <SimulatedTag />}
              </span>
              <span className="num font-semibold">{v == null ? t("noData") : pct(v * 100, lang)}</span>
            </div>
            <div
              role="meter"
              aria-label={label}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={v == null ? undefined : Math.round(v * 100)}
              aria-valuetext={v == null ? t("noData") : pct(v * 100, lang)}
              className={`h-3 overflow-hidden rounded-full ${v == null ? "border border-dashed border-line bg-transparent" : "bg-line/60"}`}
            >
              {v != null && (
                <div
                  className={`h-full rounded-full ${strong ? "bg-primary" : "bg-watch"}`}
                  style={{ width: `${Math.max(2, v * 100)}%` }}
                />
              )}
            </div>
          </li>
        );
      })}
    </ul>
  );
}

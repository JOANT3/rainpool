import {
  Bar,
  CartesianGrid,
  ComposedChart,
  LabelList,
  Line,
  ReferenceArea,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { ForecastDay } from "../lib/api";
import { num, pct, shortDay } from "../lib/format";
import { useI18n } from "../lib/i18n";

/**
 * 7-day forecast risk (line, % with green/amber/red bands) over forecast rain
 * (bars, mm). Each point is labelled with its value, and a table follows for
 * screen readers and anyone who prefers numbers.
 */
export function ForecastChart({ days }: { days: ForecastDay[] }) {
  const { t, lang } = useI18n();
  // Tamil weekday abbreviations are too wide for 7 columns on a phone: use the date number.
  const data = days.map((d, i) => ({
    ...d,
    label: i === 0 ? t("today") : lang === "ta" ? String(Number(d.date.slice(8, 10))) : shortDay(d.date, lang),
  }));
  return (
    <figure>
      <div className="h-60" role="img" aria-label={t("chartSummary")}>
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={data} margin={{ top: 22, right: 4, bottom: 0, left: -18 }}>
            <ReferenceArea yAxisId="risk" y1={0} y2={40} fill="rgb(var(--safe))" fillOpacity={0.08} />
            <ReferenceArea yAxisId="risk" y1={40} y2={70} fill="rgb(var(--watch))" fillOpacity={0.1} />
            <ReferenceArea yAxisId="risk" y1={70} y2={100} fill="rgb(var(--danger))" fillOpacity={0.1} />
            <CartesianGrid stroke="rgb(var(--line))" strokeDasharray="3 3" vertical={false} />
            <XAxis
              dataKey="label"
              tick={{ fontSize: 12, fill: "rgb(var(--muted))" }}
              axisLine={false}
              tickLine={false}
              interval={0}
            />
            <YAxis
              yAxisId="risk"
              domain={[0, 100]}
              ticks={[0, 40, 70, 100]}
              tick={{ fontSize: 12, fill: "rgb(var(--muted))" }}
              axisLine={false}
              tickLine={false}
              width={44}
            />
            <YAxis yAxisId="rain" orientation="right" hide domain={[0, (max: number) => Math.max(60, max * 1.6)]} />
            <Tooltip
              formatter={(v: number, name: string) =>
                name === "rain_mm" ? [`${num(v, 0, lang)} mm`, t("rainMm")] : [pct(v, lang), t("chartSummary")]
              }
              contentStyle={{ borderRadius: 12, border: "1px solid rgb(var(--line))", background: "rgb(var(--surface))" }}
            />
            <Bar yAxisId="rain" dataKey="rain_mm" fill="rgb(var(--accent) / 0.35)" radius={[6, 6, 0, 0]} isAnimationActive={false} />
            <Line
              yAxisId="risk"
              dataKey="overall"
              stroke="rgb(var(--ink))"
              strokeWidth={3}
              dot={{ r: 4, fill: "rgb(var(--surface))", strokeWidth: 2.5 }}
              isAnimationActive={false}
            >
              <LabelList
                dataKey="overall"
                position="top"
                formatter={(v: number) => pct(v, lang)}
                style={{ fontSize: 12, fontWeight: 700, fill: "rgb(var(--ink))" }}
              />
            </Line>
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <figcaption className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted">
        <span className="flex items-center gap-1.5">
          <span aria-hidden className="inline-block h-0.5 w-5 bg-ink" /> {t("chartSummary")}
        </span>
        <span className="flex items-center gap-1.5">
          <span aria-hidden className="inline-block h-3 w-3 rounded-sm bg-accent/40" /> {t("rainMm")} (mm)
        </span>
      </figcaption>
      <table className="sr-only">
        <caption>{t("chartSummary")}</caption>
        <tbody>
          {data.map((d) => (
            <tr key={d.date}>
              <th scope="row">{d.label}</th>
              <td>{pct(d.overall, lang)}</td>
              <td>{num(d.rain_mm, 0, lang)} mm</td>
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}

import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Reading } from "../lib/api";
import { num, timeShort } from "../lib/format";
import { useI18n } from "../lib/i18n";

type Metric = "water_level_cm" | "soil_moisture_pct" | "rain_mm_24h";
const UNIT: Record<Metric, string> = { water_level_cm: "cm", soil_moisture_pct: "%", rain_mm_24h: "mm" };

/** Small area chart of one sensor value over time, with a text summary for screen readers. */
export function SensorChart({ readings, metric, label }: { readings: Reading[]; metric: Metric; label: string }) {
  const { lang } = useI18n();
  // Keep the chart light on cheap phones: at most ~120 points.
  const step = Math.max(1, Math.ceil(readings.length / 120));
  const data = readings.filter((_, i) => i % step === 0 || i === readings.length - 1).map((r) => ({
    ts: r.ts * 1000,
    v: r[metric],
  }));
  if (data.length < 2) return null;
  const vals = data.map((d) => d.v);
  const summary = `${label}: ${num(Math.min(...vals), 1, lang)} – ${num(Math.max(...vals), 1, lang)} ${UNIT[metric]}`;
  return (
    <figure>
      <div className="h-28" role="img" aria-label={summary}>
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={data} margin={{ top: 6, right: 4, bottom: 0, left: -18 }}>
            <defs>
              <linearGradient id={`g-${metric}`} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="rgb(var(--primary))" stopOpacity={0.35} />
                <stop offset="100%" stopColor="rgb(var(--primary))" stopOpacity={0.02} />
              </linearGradient>
            </defs>
            <CartesianGrid stroke="rgb(var(--line))" strokeDasharray="3 3" vertical={false} />
            <XAxis
              dataKey="ts"
              type="number"
              domain={["dataMin", "dataMax"]}
              tickFormatter={(v) => timeShort(v, lang)}
              tick={{ fontSize: 12, fill: "rgb(var(--muted))" }}
              tickCount={3}
              axisLine={false}
              tickLine={false}
            />
            <YAxis
              tick={{ fontSize: 12, fill: "rgb(var(--muted))" }}
              axisLine={false}
              tickLine={false}
              width={44}
              domain={["auto", "auto"]}
            />
            <Tooltip
              labelFormatter={(v) => timeShort(Number(v), lang)}
              formatter={(v: number) => [`${num(v, 1, lang)} ${UNIT[metric]}`, label]}
              contentStyle={{ borderRadius: 12, border: "1px solid rgb(var(--line))", background: "rgb(var(--surface))" }}
            />
            <Area
              type="monotone"
              dataKey="v"
              stroke="rgb(var(--primary))"
              strokeWidth={2.5}
              fill={`url(#g-${metric})`}
              isAnimationActive={false}
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
      <figcaption className="sr-only">{summary}</figcaption>
    </figure>
  );
}

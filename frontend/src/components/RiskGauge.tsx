import { Cell, Pie, PieChart, ResponsiveContainer } from "recharts";
import type { Level } from "../lib/api";
import { pct } from "../lib/format";
import { useI18n, type Key } from "../lib/i18n";

// Zones match the backend levels: green < 40, amber 40-69, red >= 70.
const ZONES = [
  { value: 40, color: "rgb(var(--safe) / 0.25)" },
  { value: 30, color: "rgb(var(--watch) / 0.25)" },
  { value: 30, color: "rgb(var(--danger) / 0.25)" },
];
const FILL: Record<Level, string> = {
  green: "rgb(var(--safe))",
  amber: "rgb(var(--watch))",
  red: "rgb(var(--danger))",
};

/** Semicircle gauge (Recharts) for the overall risk score, 0-100. */
export function RiskGauge({ score, level }: { score: number; level: Level }) {
  const { t, lang } = useI18n();
  const v = Math.max(0, Math.min(100, score));
  const label = `${t("riskToday")}: ${pct(v, lang)}, ${t(`level_${level}` as Key)}`;
  return (
    <div role="img" aria-label={label} className="relative mx-auto h-32 w-64 max-w-full">
      <ResponsiveContainer width="100%" height="100%">
        <PieChart>
          {/* zone track */}
          <Pie
            data={ZONES}
            dataKey="value"
            startAngle={180}
            endAngle={0}
            cx="50%"
            cy="100%"
            innerRadius={98}
            outerRadius={124}
            stroke="none"
            isAnimationActive={false}
          >
            {ZONES.map((z, i) => (
              <Cell key={i} fill={z.color} />
            ))}
          </Pie>
          {/* value arc */}
          <Pie
            data={[{ value: v }, { value: 100 - v }]}
            dataKey="value"
            startAngle={180}
            endAngle={0}
            cx="50%"
            cy="100%"
            innerRadius={100}
            outerRadius={122}
            stroke="none"
            cornerRadius={6}
            isAnimationActive={false}
          >
            <Cell fill={FILL[level]} />
            <Cell fill="transparent" />
          </Pie>
        </PieChart>
      </ResponsiveContainer>
      <div className="absolute inset-x-0 bottom-0 text-center" aria-hidden>
        <div className="num text-4xl font-bold leading-none">{pct(v, lang)}</div>
      </div>
    </div>
  );
}

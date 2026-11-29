import { ArrowCounterClockwise, Play, SlidersHorizontal } from "@phosphor-icons/react";
import { useEffect, useState } from "react";
import { Card, CardTitle, ErrorState, Notice, Skeleton } from "../components/ui";
import { api, type DemoState, type Health } from "../lib/api";
import { useI18n, type Key } from "../lib/i18n";
import { usePoll } from "../lib/usePoll";

const ORDER = ["normal", "forecast_flood", "flood", "drought", "sensor_fraud", "offline"];

export function Demo() {
  const { t } = useI18n();
  const { data, error, refresh } = usePoll(async () => {
    const [demo, health] = await Promise.all([api.demo(), api.health()]);
    return { demo, health } as { demo: DemoState; health: Health };
  }, 5000);
  const [speed, setSpeed] = useState(60);
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    if (data) setSpeed(data.demo.speed);
    // only on first load
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data === null]);

  if (!data && error) return <ErrorState onRetry={refresh} />;
  if (!data) return <Skeleton className="h-96" />;

  const run = async (name: string) => {
    setBusy(name);
    setMsg(null);
    try {
      await api.setScenario(name, speed);
      await refresh();
    } finally {
      setBusy(null);
    }
  };
  const reset = async () => {
    setBusy("reset");
    try {
      await api.reset();
      setMsg(t("resetDone"));
      await refresh();
    } finally {
      setBusy(null);
    }
  };

  const names = [...ORDER.filter((n) => n in data.demo.available), ...Object.keys(data.demo.available).filter((n) => !ORDER.includes(n))];

  return (
    <>
      <h1 className="flex items-center gap-2 text-2xl font-bold">
        <SlidersHorizontal aria-hidden className="h-7 w-7 text-primary" />
        {t("demoTitle")}
      </h1>
      <Notice>{t("demoIntro")}</Notice>

      <Card aria-labelledby="sc-h">
        <CardTitle id="sc-h">{t("scenario")}</CardTitle>
        <ul className="space-y-2">
          {names.map((n) => {
            const active = data.demo.name === n;
            return (
              <li key={n}>
                <button
                  type="button"
                  onClick={() => run(n)}
                  disabled={busy !== null}
                  aria-pressed={active}
                  className={`flex min-h-14 w-full cursor-pointer items-center gap-3 rounded-xl border p-3 text-left transition-colors disabled:cursor-wait ${
                    active ? "border-primary bg-primary-soft" : "border-line bg-surface hover:bg-primary-soft/50"
                  }`}
                >
                  <Play weight={active ? "fill" : "regular"} aria-hidden className="h-6 w-6 shrink-0 text-primary" />
                  <span className="min-w-0 flex-1">
                    <span className="block font-mono font-semibold">{n}</span>
                    <span className="block text-sm text-muted">{data.demo.available[n]}</span>
                  </span>
                  {active && <span className="rounded-full bg-primary px-2 py-0.5 text-xs font-bold text-on-primary">{t("active")}</span>}
                </button>
              </li>
            );
          })}
        </ul>
      </Card>

      <Card aria-labelledby="sp-h">
        <CardTitle id="sp-h">{t("speed")}</CardTitle>
        <label htmlFor="speed" className="mb-2 block text-sm text-muted">
          {t("speedHint", { n: speed, s: (60 / speed).toFixed(speed >= 60 ? 0 : 1) })}
        </label>
        <input
          id="speed"
          type="range"
          min={1}
          max={120}
          step={1}
          value={speed}
          onChange={(e) => setSpeed(Number(e.target.value))}
          onPointerUp={() => run(data.demo.name)}
          onKeyUp={(e) => (e.key.startsWith("Arrow") ? run(data.demo.name) : undefined)}
          className="h-12 w-full cursor-pointer accent-[rgb(var(--primary))]"
        />
      </Card>

      <Card>
        <p className="mb-3 text-sm text-muted">{t(`payoutsMode_${data.health.payouts}` as Key)}</p>
        <button type="button" className="btn-quiet w-full" onClick={reset} disabled={busy !== null}>
          <ArrowCounterClockwise aria-hidden className="h-5 w-5" />
          {t("reset")}
        </button>
        {msg && (
          <p role="status" className="mt-3 text-sm font-semibold text-safe">
            {msg}
          </p>
        )}
        <p className="mt-4 text-xs text-muted">
          Simulator: <code className="font-mono">python simulator/simulate.py --url &lt;api&gt;</code>
        </p>
      </Card>
    </>
  );
}

import { Check, Circle } from "@phosphor-icons/react";
import { useI18n, type Key } from "../lib/i18n";

const STEPS: Key[] = ["step_verified", "step_rules", "step_sent", "step_paid"];

/**
 * Event verified -> Policy validated -> Contract executed -> Paid (spec 13),
 * worded for farmers. `done` = how many steps are complete (0-4).
 */
export function PayoutTimeline({ done, note }: { done: number; note?: string }) {
  const { t } = useI18n();
  return (
    <ol className="relative space-y-0">
      {STEPS.map((key, i) => {
        const complete = i < done;
        const last = i === STEPS.length - 1;
        return (
          <li key={key} className="relative flex gap-3 pb-4 last:pb-0">
            {!last && (
              <span
                aria-hidden
                className={`absolute left-4 top-8 h-[calc(100%-1.5rem)] w-0.5 -translate-x-1/2 ${
                  complete ? "bg-primary" : "bg-line"
                }`}
              />
            )}
            <span
              className={`relative z-10 grid h-8 w-8 shrink-0 place-items-center rounded-full ${
                complete ? "bg-primary text-on-primary" : "border-2 border-line bg-surface text-muted"
              }`}
            >
              {complete ? (
                <Check weight="bold" aria-hidden className="h-4 w-4" />
              ) : (
                <Circle aria-hidden className="h-3 w-3" />
              )}
            </span>
            <div className="pt-1">
              <p className={`font-semibold ${complete ? "" : "text-muted"}`}>
                {t(key)}
                <span className="sr-only">{complete ? " (done)" : " (not yet)"}</span>
              </p>
              {last && note && <p className="text-sm text-muted">{note}</p>}
            </div>
          </li>
        );
      })}
    </ol>
  );
}

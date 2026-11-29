import { ArrowLeft, CheckCircle, Fingerprint, MinusCircle, XCircle } from "@phosphor-icons/react";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { EvidenceBars } from "../components/EvidenceBars";
import { PayoutTimeline } from "../components/PayoutTimeline";
import { Card, CardTitle, ErrorState, Notice, Skeleton } from "../components/ui";
import { ApiError, api, type Check, type Decision, type EventDetail as Detail, type Integrity } from "../lib/api";
import { dateLong, inr, pct, shortHash } from "../lib/format";
import { useI18n } from "../lib/i18n";
import { usePoll } from "../lib/usePoll";
import { StatusPill } from "./parts";

const CHECK_LABEL: Record<string, string> = {
  sensor_online: "Sensor online",
  cross_source: "IoT vs weather vs neighbours",
  rain_rate: "Rain rate is possible",
  water_level_jump: "Water rise is possible",
  soil_vs_rain: "Soil matches the rain",
  plausibility: "Physical checks",
  anomaly_model: "Anomaly check",
};

function CheckIcon({ ok }: { ok: boolean | null }) {
  if (ok === null) return <MinusCircle aria-label="not checked" className="h-6 w-6 shrink-0 text-muted" />;
  return ok ? (
    <CheckCircle weight="fill" aria-label="pass" className="h-6 w-6 shrink-0 text-safe" />
  ) : (
    <XCircle weight="fill" aria-label="fail" className="h-6 w-6 shrink-0 text-danger" />
  );
}

function ChecksList({ checks }: { checks: Check[] }) {
  return (
    <ul className="space-y-2">
      {checks.map((c) => (
        <li key={c.name} className="flex gap-3 rounded-xl bg-bg p-3">
          <CheckIcon ok={c.status === "n/a" ? null : c.status === "pass"} />
          <div className="min-w-0">
            <p className="font-semibold">{CHECK_LABEL[c.name] ?? c.name}</p>
            <p className="text-sm text-muted [overflow-wrap:anywhere]">{c.detail}</p>
          </div>
        </li>
      ))}
    </ul>
  );
}

function RulesList({ d }: { d: Decision }) {
  return (
    <ul className="space-y-2">
      {d.checks.map((c) => (
        <li key={c.rule} className="flex gap-3 rounded-xl bg-bg p-3">
          <CheckIcon ok={c.passed} />
          <p className="text-sm">{c.detail}</p>
        </li>
      ))}
    </ul>
  );
}

function stepsDone(e: Detail): number {
  if (e.payout_status === "paid") return 4;
  if (e.verification_status !== "verified") return 0;
  return e.policy_check.eligible ? 2 : 1;
}

export function EventDetail() {
  const { id = "" } = useParams();
  const { t, lang } = useI18n();
  const { data: e, error, refresh } = usePoll(() => api.event(id), 5000);
  const [busy, setBusy] = useState(false);
  const [payMsg, setPayMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [integrity, setIntegrity] = useState<Integrity | null>(null);

  if (!e && error) {
    const notFound = error instanceof ApiError && error.status === 404;
    return <ErrorState onRetry={refresh} message={notFound ? `${id}: not found` : undefined} />;
  }
  if (!e) return <Skeleton className="h-96" />;

  const pay = async () => {
    setBusy(true);
    setPayMsg(null);
    try {
      const r = await api.pay(id);
      setPayMsg({ ok: true, text: r.decision.reasons[0] });
    } catch (err) {
      const d = err instanceof ApiError ? (err.detail as { decision?: Decision; message?: string }) : null;
      setPayMsg({ ok: false, text: d?.decision?.reasons[0] ?? d?.message ?? t("cantReach") });
    } finally {
      setBusy(false);
      void refresh();
    }
  };

  const check = async () => {
    try {
      setIntegrity(await api.integrity(id));
    } catch {
      setIntegrity(null);
    }
  };

  return (
    <>
      <Link to="/" className="btn-quiet -ml-1 w-fit min-h-11 px-3 text-sm">
        <ArrowLeft aria-hidden className="h-5 w-5" />
        {t("backToHome")}
      </Link>

      <Card aria-labelledby="ev-h">
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="text-sm text-muted">{t("eventDetail")}</p>
            <h1 id="ev-h" className="text-2xl font-bold">
              {t(e.type)} · {e.event_id}
            </h1>
            <p className="text-muted">{dateLong(e.started_at, lang)}</p>
          </div>
          <StatusPill status={e.verification_status} />
        </div>
        <div className="mt-3 space-y-2">
          {e.reasons.slice(0, 3).map((r) => (
            <p key={r} className="text-sm [overflow-wrap:anywhere]">
              {r}
            </p>
          ))}
          {e.manual_review && <Notice tone="watch">{t("manualReview")}</Notice>}
        </div>
      </Card>

      <Card aria-labelledby="conf-h">
        <div className="mb-3 flex items-baseline justify-between">
          <CardTitle id="conf-h">{t("howSure")}</CardTitle>
          <span className="num text-2xl font-bold">{pct(e.confidence * 100, lang)}</span>
        </div>
        <EvidenceBars evidence={e.evidence} />
      </Card>

      <Card aria-labelledby="checks-h">
        <CardTitle id="checks-h">{t("checksTitle")}</CardTitle>
        <ChecksList checks={e.checks} />
      </Card>

      <Card aria-labelledby="rules-h">
        <CardTitle id="rules-h">{t("payoutRules")}</CardTitle>
        <PayoutTimeline done={stepsDone(e)} />
        <div className="mt-4">
          <RulesList d={e.policy_check} />
        </div>
        {e.payout ? (
          <p className="mt-4 rounded-xl bg-safe-soft p-3 font-semibold text-safe">
            {inr(e.payout.amount_inr, lang)} · {e.payout.amount_token} {e.payout.token}
            {e.payout.simulated ? ` · ${t("simulatedPay")}` : ""}
          </p>
        ) : (
          e.payout_status !== "rejected" && (
            <button type="button" className="btn-primary mt-4 w-full" onClick={pay} disabled={busy} aria-busy={busy}>
              {busy ? t("paying") : t("payNow")}
            </button>
          )
        )}
        {payMsg && (
          <p role="status" className={`mt-3 rounded-xl p-3 text-sm ${payMsg.ok ? "bg-safe-soft text-safe" : "bg-watch-soft text-watch"}`}>
            {payMsg.text}
          </p>
        )}
      </Card>

      {e.event_hash && (
        <Card aria-labelledby="int-h">
          <CardTitle id="int-h" icon={<Fingerprint aria-hidden className="h-6 w-6 text-primary" />}>
            {t("receipt")}
          </CardTitle>
          <p className="font-mono text-sm [overflow-wrap:anywhere]">{shortHash(e.event_hash, 10)}</p>
          <button type="button" className="btn-quiet mt-3 w-full" onClick={check}>
            {t("verifyIntegrity")}
          </button>
          {integrity && (
            <div role="status" className="mt-3 space-y-1 text-sm">
              <p className={`font-semibold ${integrity.status === "ok" ? "text-safe" : "text-danger"}`}>
                {integrity.status === "ok" ? t("integrityOk") : t("integrityBad")}
              </p>
              <p className="text-muted">{integrity.detail}</p>
            </div>
          )}
        </Card>
      )}
    </>
  );
}

import { Coins } from "@phosphor-icons/react";
import { Link } from "react-router-dom";
import { PayoutTimeline } from "../components/PayoutTimeline";
import { Card, ErrorState, Notice, Pill, Skeleton } from "../components/ui";
import { api, type Payout } from "../lib/api";
import { dateLong, inr, shortHash } from "../lib/format";
import { useI18n, type Key } from "../lib/i18n";
import { usePoll } from "../lib/usePoll";

export function PayoutCard({ p }: { p: Payout }) {
  const { t, lang } = useI18n();
  return (
    <Card as="article">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="num text-3xl font-bold">{inr(p.amount_inr, lang)}</p>
          <p className="text-muted">
            {t(`tier_${p.tier}` as Key)} · <Link className="underline" to={`/events/${p.event_id}`}>{p.event_id}</Link>
          </p>
          <p className="text-sm text-muted">{dateLong(p.created_at, lang)}</p>
        </div>
        {p.simulated && <Pill tone="neutral">{t("simulatedPay")}</Pill>}
      </div>
      <div className="mt-4">
        <PayoutTimeline done={4} />
      </div>
      <details className="mt-3 rounded-xl bg-bg p-3 text-sm">
        <summary className="cursor-pointer font-semibold">{t("receipt")}</summary>
        <dl className="mt-2 grid grid-cols-[auto,1fr] gap-x-3 gap-y-1 [overflow-wrap:anywhere]">
          <dt className="text-muted">Amount</dt>
          <dd className="num">
            {p.amount_token} {p.token} ({t("demoCurrency")})
          </dd>
          <dt className="text-muted">Ref</dt>
          <dd className="font-mono" title={p.tx_hash ?? ""}>
            {shortHash(p.tx_hash, 8)}
          </dd>
          {p.block_number != null && (
            <>
              <dt className="text-muted">Block</dt>
              <dd className="num">
                {p.block_number} ({p.network})
              </dd>
            </>
          )}
        </dl>
      </details>
    </Card>
  );
}

export function Payouts() {
  const { t, lang } = useI18n();
  const { data, error, refresh } = usePoll(api.payouts, 5000);
  if (!data && error) return <ErrorState onRetry={refresh} />;
  if (!data) return <Skeleton className="h-64" />;
  return (
    <>
      <h1 className="flex items-center gap-2 text-2xl font-bold">
        <Coins aria-hidden className="h-7 w-7 text-primary" />
        {t("yourPayouts")}
      </h1>
      {data.payouts.length === 0 ? (
        <Notice>{t("noPayouts")}</Notice>
      ) : (
        <>
          <Card>
            <p className="text-sm text-muted">{t("totalPaid")}</p>
            <p className="num text-3xl font-bold">{inr(data.total_inr, lang)}</p>
          </Card>
          {data.payouts.map((p) => (
            <PayoutCard key={p.event_id} p={p} />
          ))}
        </>
      )}
    </>
  );
}

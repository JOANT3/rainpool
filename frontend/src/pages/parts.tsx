import { CaretRight, CheckCircle, Drop, Question, Waves, WarningOctagon } from "@phosphor-icons/react";
import { Link } from "react-router-dom";
import { Pill, type Tone } from "../components/ui";
import type { RainEvent, VerificationStatus } from "../lib/api";
import { dateLong } from "../lib/format";
import { useI18n, type Key } from "../lib/i18n";

const STATUS: Record<VerificationStatus, { tone: Tone; Icon: typeof CheckCircle }> = {
  verified: { tone: "safe", Icon: CheckCircle },
  anomaly: { tone: "danger", Icon: WarningOctagon },
  insufficient_data: { tone: "neutral", Icon: Question },
};

export function StatusPill({ status }: { status: VerificationStatus }) {
  const { t } = useI18n();
  const { tone, Icon } = STATUS[status];
  return (
    <Pill tone={tone} icon={<Icon weight="fill" aria-hidden className="h-4 w-4" />}>
      {t(`status_${status}` as Key)}
    </Pill>
  );
}

export function EventRow({ e }: { e: RainEvent }) {
  const { t, lang } = useI18n();
  const TypeIcon = e.type === "flood" ? Waves : Drop;
  return (
    <Link
      to={`/events/${e.event_id}`}
      className="flex min-h-16 cursor-pointer items-center gap-3 rounded-xl px-1 py-2 hover:bg-primary-soft/40"
    >
      <span className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-bg">
        <TypeIcon aria-hidden className="h-5 w-5 text-primary" />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block font-semibold">
          {t(e.type)} · {e.event_id}
        </span>
        <span className="block text-sm text-muted">{dateLong(e.started_at, lang)}</span>
      </span>
      <StatusPill status={e.verification_status} />
      <CaretRight aria-hidden className="h-5 w-5 shrink-0 text-muted" />
    </Link>
  );
}

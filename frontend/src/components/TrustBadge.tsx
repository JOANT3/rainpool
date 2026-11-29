import { CellSignalFull, CellSignalSlash } from "@phosphor-icons/react";
import type { Verification } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { Pill } from "./ui";

/** Is the field sensor sending, in plain words. */
export function TrustBadge({ v }: { v: Verification | null }) {
  const { t } = useI18n();
  if (!v) return null;
  return v.online ? (
    <Pill tone="safe" icon={<CellSignalFull weight="bold" aria-hidden className="h-4 w-4" />}>
      {t("sensorOnline")}
    </Pill>
  ) : (
    <Pill tone="watch" icon={<CellSignalSlash weight="bold" aria-hidden className="h-4 w-4" />}>
      {t("sensorOffline")}
    </Pill>
  );
}

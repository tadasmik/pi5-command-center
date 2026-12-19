const CHICAGO = "America/Chicago";

export function formatChicago(iso: string | null | undefined): string {
  if (!iso) return "—";
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return new Intl.DateTimeFormat("en-US", {
    timeZone: CHICAGO,
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(parsed);
}

export function formatNumber(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return value.toFixed(digits);
}

export const REASON_LABELS: Record<string, string> = {
  disk: "Disk used ≥ 80%",
  temp: "CPU temp ≥ 75°C",
  failed_units: "Failed systemd units",
  gateway: "openclaw-gateway inactive",
};

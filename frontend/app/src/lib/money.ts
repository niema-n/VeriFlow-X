/** Montants en chaîne décimale : parsing, somme et affichage en BigInt (centimes), jamais en flottant. */
export function parseCents(value: string | number | null | undefined): bigint | null {
  if (value === null || value === undefined) return null;
  const text = String(value).trim();
  const match = /^(\d+)(?:\.(\d{1,2}))?$/.exec(text);
  if (!match) return null;
  return BigInt(match[1]) * 100n + BigInt((match[2] ?? "").padEnd(2, "0") || "0");
}

export function sumByCurrency(items: { amount: string | number | null | undefined; currency: string | null | undefined }[]): Record<string, bigint> {
  const totals: Record<string, bigint> = {};
  for (const item of items) {
    const cents = parseCents(item.amount);
    if (cents === null || !item.currency) continue;
    totals[item.currency] = (totals[item.currency] ?? 0n) + cents;
  }
  return totals;
}

const SYMBOLS: Record<string, string> = { EUR: "€", MAD: "MAD" };

export function formatCents(cents: bigint, currency?: string | null): string {
  const negative = cents < 0n;
  const abs = negative ? -cents : cents;
  const integer = (abs / 100n).toString().replace(/\B(?=(\d{3})+(?!\d))/g, "\u202f");
  const fraction = (abs % 100n).toString().padStart(2, "0");
  const symbol = currency ? `\u00a0${SYMBOLS[currency] ?? currency}` : "";
  return `${negative ? "−" : ""}${integer},${fraction}${symbol}`;
}

export function formatAmount(value: string | number | null | undefined, currency?: string | null): string {
  const cents = parseCents(value);
  return cents === null ? "—" : formatCents(cents, currency);
}

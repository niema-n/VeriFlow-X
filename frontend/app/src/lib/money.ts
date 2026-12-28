import { minorUnits } from "./currencies";

/** Montants en chaîne décimale : parsing, somme et affichage en BigInt, jamais en flottant.
 *  L'unité entière est la plus petite unité de la devise : centime (EUR), millime (TND), yen (JPY). */
function split(value: string | number | null | undefined): [string, string] | null {
  if (value === null || value === undefined) return null;
  const match = /^(\d+)(?:\.(\d+))?$/.exec(String(value).trim());
  return match ? [match[1]!, (match[2] ?? "").replace(/0+$/, "")] : null;
}

/** null si la valeur a plus de décimales que la devise : elle n'est ni arrondie ni additionnée. */
export function parseCents(value: string | number | null | undefined, currency?: string | null): bigint | null {
  const parts = split(value);
  const units = minorUnits(currency);
  if (!parts || parts[1].length > units) return null;
  return BigInt(parts[0] + parts[1].padEnd(units, "0"));
}

export function sumByCurrency(items: { amount: string | number | null | undefined; currency: string | null | undefined }[]): Record<string, bigint> {
  const totals: Record<string, bigint> = {};
  for (const item of items) {
    const cents = parseCents(item.amount, item.currency);
    if (cents === null || !item.currency) continue;
    totals[item.currency] = (totals[item.currency] ?? 0n) + cents;
  }
  return totals;
}

const SYMBOLS: Record<string, string> = { EUR: "€", MAD: "MAD" };

function written(integer: string, fraction: string, currency?: string | null): string {
  const grouped = integer.replace(/\B(?=(\d{3})+(?!\d))/g, "\u202f");
  const symbol = currency ? `\u00a0${SYMBOLS[currency] ?? currency}` : "";
  return `${grouped}${fraction ? `,${fraction}` : ""}${symbol}`;
}

export function formatCents(cents: bigint, currency?: string | null): string {
  const negative = cents < 0n;
  const units = minorUnits(currency);
  const digits = (negative ? -cents : cents).toString().padStart(units + 1, "0");
  const cut = digits.length - units;
  return `${negative ? "−" : ""}${written(digits.slice(0, cut), digits.slice(cut), currency)}`;
}

/** Affiche la valeur telle qu'enregistrée : aucune décimale significative n'est retirée. */
export function formatAmount(value: string | number | null | undefined, currency?: string | null): string {
  const parts = split(value);
  return parts ? written(BigInt(parts[0]).toString(), parts[1].padEnd(minorUnits(currency), "0"), currency) : "—";
}

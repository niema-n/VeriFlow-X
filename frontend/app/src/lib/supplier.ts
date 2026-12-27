/** Comparaison de raisons sociales : accents, casse, ponctuation et formes juridiques ne font pas une divergence. */
const LEGAL = /\b(sarl|sa|sas|ltd|llc|inc|gmbh|plc|pty|limited|co|company|ste|societe)\b/g;
export const supplierKey = (name: string) =>
  name.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, " ").replace(LEGAL, " ").replace(/\s+/g, " ").trim();
export function supplierDiverges(entered: string, read: string | null | undefined): boolean {
  if (!read) return false;
  const a = supplierKey(entered), b = supplierKey(read);
  return !!a && !!b && a !== b && !a.includes(b) && !b.includes(a);
}

/** Rien n'a été saisi à l'import : c'est un état à traiter, pas le nom d'un fournisseur. */
export const UNCONFIRMED_SUPPLIER = "Fournisseur à confirmer";
export const isUnconfirmed = (entered: string) => entered === UNCONFIRMED_SUPPLIER || entered.trim() === "";

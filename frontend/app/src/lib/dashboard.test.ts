import { describe, expect, it } from "vitest";
import { bucketRange, delta, periodRange, signed } from "./dashboard";

describe("tableau de bord", () => {
  it("borne les périodes en jours locaux", () => {
    expect(periodRange({ period: "7", from: "", to: "" }, new Date(2026, 2, 12))).toEqual({ from: "2026-03-06", to: "2026-03-12" });
    expect(periodRange({ period: "today", from: "", to: "" }, new Date(2026, 0, 1))).toEqual({ from: "2026-01-01", to: "2026-01-01" });
    expect(periodRange({ period: "all", from: "x", to: "y" })).toEqual({ from: null, to: null });
  });
  it("traduit un regroupement en bornes", () => {
    expect(bucketRange("2026-02")).toEqual({ from: "2026-02-01", to: "2026-02-28" });
    expect(bucketRange("2026-03-11")).toEqual({ from: "2026-03-11", to: "2026-03-11" });
  });
  it("n'invente pas de comparaison", () => {
    expect(delta(5, undefined)).toBeNull();
    expect([signed(delta(5, 2)!), signed(-4), signed(0)]).toEqual(["+3", "−4", "±0"]);
  });
});

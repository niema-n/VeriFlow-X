import { describe, expect, it } from "vitest";
import type { Point } from "@/lib/geometry";
import { estimatedDpi, isFrozen, isStable, liveProblems, mainAdvice, nextDelay } from "@/lib/scan";

const sheet = (dx = 0): Point[] => [[100 + dx, 100], [900 + dx, 100], [900 + dx, 1200], [100 + dx, 1200]];

describe("stabilité et consignes de la capture en direct", () => {
  it("exige plusieurs images immobiles, sans image vide entre elles", () => {
    expect(isStable([sheet(), sheet()], 1920, 1440)).toBe(false);
    expect(isStable([sheet(), sheet(5), sheet(2)], 1920, 1440)).toBe(true);
    expect(isStable([sheet(), sheet(200), sheet()], 1920, 1440)).toBe(false);
    expect(isStable([sheet(), null, sheet()], 1920, 1440)).toBe(false);
    expect(isStable([null, sheet(900), sheet(), sheet(), sheet()], 1920, 1440)).toBe(true);
    expect(isStable([sheet(), [sheet()[2]!, sheet()[0]!, sheet()[3]!, sheet()[1]!], sheet()], 1920, 1440)).toBe(true);  // ordre des coins indifférent
  });
  it("calcule la résolution sur la capture pleine taille et ne bloque pas sur la seule inclinaison", () => {
    expect(estimatedDpi(sheet())).toBe(97);
    expect(liveProblems(["tilted", "low_resolution"], sheet())).toEqual([]);
    expect(liveProblems(["shadows", "tilted"], sheet())).toEqual(["shadows"]);
    const small: Point[] = [[0, 0], [300, 0], [300, 420], [0, 420]];
    expect(liveProblems([], small)).toEqual(["below_automatic_minimum"]);
  });
});

describe("consignes, fraîcheur et cadence", () => {
  it("n'affiche jamais « reculez » et « rapprochez-vous » ensemble", () => {
    expect(mainAdvice(["below_automatic_minimum", "document_cut", "too_far"])).toBe("document_cut");
    expect(mainAdvice(["low_sharpness", "too_far"])).toBe("too_far");
    expect(mainAdvice(["too_dark", "low_sharpness"])).toBe("too_dark");
    expect(mainAdvice([])).toBeNull();
  });
  it("déclare figée une image sans nouvelle trame", () => {
    expect(isFrozen(null, 5000)).toBe(false);
    expect(isFrozen(4000, 5000)).toBe(false);
    expect(isFrozen(1000, 5000)).toBe(true);
  });
  it("ralentit quand l'analyse est lente ou refusée, sans jamais s'arrêter", () => {
    expect(nextDelay(50, 0)).toBe(600);
    expect(nextDelay(800, 0)).toBe(1600);
    expect(nextDelay(50, 2)).toBe(2400);
    expect(nextDelay(5000, 9)).toBe(10_000);
  });
});

import { describe, expect, it } from "vitest";
import { axisTop } from "./axis";
import { checked, daysLeft } from "./runs";
import type { RunStats } from "./types";

const stats = (statements: RunStats["statements"]) => ({ statements }) as RunStats;

describe("reading aids for runs", () => {
  it("counts only statements that are in the report", () => {
    expect(checked(stats({ supported: 8, corrected: 1, unchecked: 1, removed: 5 }))).toEqual({ confirmed: 9, total: 10 });
    expect(checked(stats({ removed: 5 }))).toBeNull();
    expect(checked(null)).toBeNull();
  });

  it("counts whole days until a run is deleted", () => {
    const now = Date.parse("2027-01-01T12:00:00Z");
    expect(daysLeft("2027-01-04T11:00:00Z", now)).toBe(2);
    expect(daysLeft("2026-12-31T00:00:00Z", now)).toBe(0);
    expect(daysLeft(null, now)).toBeNull();
  });

  it("ends the axis on a number whose half is whole", () => {
    expect([0, 1, 2, 3, 5, 10, 11, 21, 41, 101].map(axisTop)).toEqual([2, 2, 2, 4, 10, 10, 20, 40, 100, 200]);
  });
});

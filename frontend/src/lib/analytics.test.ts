import { describe, expect, it } from "vitest";
import { everyDay } from "./analytics";

const NOW = Date.parse("2027-01-02T09:30:00Z");
const day = (date: string, succeeded = 1) => ({ date, succeeded, failed: 0, cancelled: 0 });

describe("everyDay", () => {
  it("fills in the days without a run", () => {
    const days = everyDay([day("2026-12-28"), day("2027-01-01", 3)], 7, NOW);
    expect(days.map(({ date, succeeded }) => [date, succeeded])).toEqual([
      ["2026-12-27", 0],
      ["2026-12-28", 1],
      ["2026-12-29", 0],
      ["2026-12-30", 0],
      ["2026-12-31", 0],
      ["2027-01-01", 3],
      ["2027-01-02", 0],
    ]);
  });

  it("has every day of the period when there was no run", () => {
    expect(everyDay([], 30, NOW)).toHaveLength(30);
  });

  it("keeps a run of the day on which the period begins", () => {
    const days = everyDay([day("2026-12-26")], 7, NOW);
    expect(days).toHaveLength(8);
    expect(days[0]).toEqual(day("2026-12-26"));
  });
});

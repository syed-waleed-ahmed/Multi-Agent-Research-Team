import type { DayCount } from "./types";

const DAY_MS = 86_400_000;
const dayOf = (time: number) => new Date(time).toISOString().slice(0, 10);

/**
 * One entry for every day of the period that ends `now`, in UTC. The server leaves out the days
 * without a run; on a time axis they have to be seen as empty.
 */
export function everyDay(counted: readonly DayCount[], period: number, now: number): DayCount[] {
  const known = new Map(counted.map((day) => [day.date, day]));
  const dates = [...known.keys()].sort();
  const today = dayOf(now);
  const begin = dayOf(now - (period - 1) * DAY_MS);
  // The period of the server begins at this time of the day, so its first day can be one earlier.
  const first = dates[0] !== undefined && dates[0] < begin ? dates[0] : begin;
  const last = dates.at(-1) ?? today;
  const days: DayCount[] = [];
  for (let time = Date.parse(first); ; time += DAY_MS) {
    const date = dayOf(time);
    if (date > today && date > last) return days;
    days.push(known.get(date) ?? { date, succeeded: 0, failed: 0, cancelled: 0 });
  }
}

import type { UsageOut } from "./types";

export interface RunsLeft {
  count: number;
  /** The limit that allows the fewest runs, which is the one that will stop the visitor. */
  limit: "hour" | "day" | "instance";
}

/** How many runs the visitor can start now: every limit of the server has to allow them. */
export function runsLeft(usage: UsageOut): RunsLeft {
  const limits: RunsLeft[] = [
    { limit: "day", count: usage.jobs_per_ip_per_day - usage.jobs_today },
    { limit: "hour", count: usage.jobs_per_ip_per_hour - usage.jobs_this_hour },
    { limit: "instance", count: usage.global_jobs_per_day - usage.global_jobs_today },
  ];
  const { limit, count } = limits.reduce((fewest, next) => (next.count < fewest.count ? next : fewest));
  return { limit, count: Math.max(0, count) };
}

/** Why no run is left, and when that changes. */
export const LIMIT_REACHED: Record<RunsLeft["limit"], string> = {
  hour: "You have reached the hourly limit. A run becomes free an hour after you started it.",
  day: "You have reached the daily limit. A run becomes free 24 hours after you started it.",
  instance: "All visitors together have used today's runs of this free instance.",
};

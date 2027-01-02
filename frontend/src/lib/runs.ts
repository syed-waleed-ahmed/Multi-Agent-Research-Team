/** Reading aids for the runs of a workspace. */
import { serverNow } from "./clock";
import type { JobOut, RunOut, RunStats, StageOut } from "./types";

/** Statements that are in the report, and how many of them the fact-checker confirmed. */
export function checked(stats: RunStats | null): { confirmed: number; total: number } | null {
  if (!stats) return null;
  const { supported = 0, corrected = 0, unchecked = 0 } = stats.statements;
  const total = supported + corrected + unchecked;
  return total > 0 ? { confirmed: supported + corrected, total } : null;
}

/** The agent at work, or the one that the run stopped at. */
export function currentStage(job: JobOut): StageOut | undefined {
  return job.stages.find((stage) => stage.status === "running") ?? job.stages.find((stage) => stage.status === "failed");
}

const DAY_MS = 86_400_000;

/** Whole days until a run is deleted; null if it stays. */
export function daysLeft(expiresAt: string | null, now: number): number | null {
  if (!expiresAt) return null;
  return Math.max(0, Math.floor((Date.parse(expiresAt) - serverNow(now)) / DAY_MS));
}

/** Runs that stopped and can go on, which a visitor may want to know about. */
export const needsAttention = (run: RunOut) => run.status === "failed" && run.resumable;

import { Play, RotateCcw } from "lucide-react";
import type { ApiError } from "../../lib/api";
import { describeJobError } from "../../lib/labels";
import type { JobOut } from "../../lib/types";
import { Alert } from "../ui/Alert";
import { Button } from "../ui/Button";
import { Spinner } from "../ui/Spinner";
import { ErrorNotice } from "./ErrorNotice";

interface JobOutcomeProps {
  job: JobOut;
  /** Start the same request once more. */
  onRetry: () => void;
  /** Go on from where it stopped; null if that is not possible here. */
  onResume: (() => void) | null;
  busy: boolean;
  error: ApiError | null;
}

/** Explains a failed or cancelled run, and how to get a report after all. */
export function JobOutcome({ job, onRetry, onResume, busy, error }: JobOutcomeProps) {
  if (job.status !== "failed" && job.status !== "cancelled") return null;

  const cancelled = job.status === "cancelled";
  const { title, message, hint } = cancelled
    ? { title: "This run was cancelled", message: job.error?.message || "The research run was cancelled.", hint: null }
    : describeJobError(job.error?.code ?? "", job.error?.message ?? "");

  return (
    <div className="space-y-3">
      <Alert
        role="alert"
        tone={cancelled ? "info" : job.error?.code === "rate_limited" ? "warning" : "danger"}
        title={title}
        actions={
          <>
            {onResume && (
              <Button onClick={onResume} disabled={busy}>
                {busy ? <Spinner /> : <Play aria-hidden="true" className="size-4" />}
                Continue this run
              </Button>
            )}
            <Button variant="secondary" onClick={onRetry} disabled={busy}>
              {busy && !onResume ? <Spinner /> : <RotateCcw aria-hidden="true" className="size-4" />}
              {cancelled || onResume ? "Start again" : "Try again with the same settings"}
            </Button>
          </>
        }
      >
        <p data-testid="job-error-message">{message}</p>
        {hint && <p className="mt-1">{hint}</p>}
        {onResume && (
          <p className="mt-1">
            What the agents already have is kept. Continuing goes on from there and does not count as a new run.
          </p>
        )}
      </Alert>
      {error && <ErrorNotice error={error} />}
    </div>
  );
}

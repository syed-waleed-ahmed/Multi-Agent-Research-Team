import { api, toApiError } from "../../lib/api";
import { isActive, type JobOut } from "../../lib/types";
import { ConfirmDialog } from "../ui/ConfirmDialog";
import { useNotice } from "../ui/noticeContext";

interface DeleteRunsProps {
  /** The runs to delete; null while the dialog is closed. */
  runs: readonly JobOut[] | null;
  onClose: () => void;
  /** Called when all of them are gone, and also when only some are. */
  onDeleted: () => void;
}

/** Asks before runs are deleted for good. */
export function DeleteRuns({ runs, onClose, onDeleted }: DeleteRunsProps) {
  const notify = useNotice();
  const count = runs?.length ?? 0;
  const what = count === 1 ? "run" : `${count} runs`;
  const active = runs?.filter((run) => isActive(run.status)).length ?? 0;

  const remove = async () => {
    let deleted = 0;
    try {
      for (const { id } of runs ?? []) {
        await api.deleteRun(id).catch((caught: unknown) => {
          // Already gone, e.g. deleted in another tab.
          if (toApiError(caught).status !== 404) throw caught;
        });
        deleted += 1;
      }
      notify(count === 1 ? "The run is deleted." : `${count} runs are deleted.`);
    } finally {
      if (deleted > 0) onDeleted();
    }
  };

  return (
    <ConfirmDialog
      open={runs !== null}
      onClose={onClose}
      title={`Delete ${what}?`}
      action={`Delete ${what}`}
      onConfirm={remove}
    >
      {count === 1 && runs?.[0] && <p className="mb-2 font-semibold wrap-break-word text-fg">{runs[0].topic}</p>}
      <p>
        The report, its evidence and its activity log are deleted for everybody who has the link. This cannot be undone.
        {active > 0 && (count === 1 ? " The run is still at work and is stopped." : " Runs that are still at work are stopped.")}
      </p>
    </ConfirmDialog>
  );
}

import { CopyPlus, FolderInput, Link2, MessageCircleQuestionMark, Pin, PinOff, Trash } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { api, toApiError, type ApiError } from "../../lib/api";
import { copyText } from "../../lib/clipboard";
import { formatDate } from "../../lib/format";
import type { JobOut, OwnRun } from "../../lib/types";
import { DeleteRuns } from "../runs/DeleteRuns";
import { MoveRuns } from "../runs/MoveRuns";
import { useWorkspace } from "../shell/workspaceContext";
import { Button } from "../ui/Button";
import { useNotice } from "../ui/noticeContext";
import { buttonClasses } from "../ui/styles";
import { ErrorNotice } from "./ErrorNotice";

interface RunActionsProps {
  job: JobOut;
  /** Null for a run of another workspace, which can only be looked at. */
  own: OwnRun | null;
  onOwnChange: (own: OwnRun) => void;
  /** Its findings are stored, so further questions can build on them. */
  canContinue: boolean;
}

/** Where the run is kept, and what can be done with it. */
export function RunActions({ job, own, onOwnChange, canContinue }: RunActionsProps) {
  const navigate = useNavigate();
  const notify = useNotice();
  const { projects } = useWorkspace();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [dialog, setDialog] = useState<"move" | "delete" | null>(null);
  const project = projects.data?.find((item) => item.id === own?.project_id);

  const pin = async () => {
    if (!own) return;
    setBusy(true);
    setError(null);
    try {
      const { project_id, pinned, expires_at } = await api.changeRun(job.id, { pinned: !own.pinned });
      onOwnChange({ project_id, pinned, expires_at });
      notify(pinned ? "The run is pinned and no longer expires." : "The run is no longer pinned.");
    } catch (caught) {
      setError(toApiError(caught));
    } finally {
      setBusy(false);
    }
  };
  const moved = async () => {
    projects.refresh();
    const detail = await api.getJob(job.id).catch(() => null);
    if (detail?.own) onOwnChange(detail.own);
  };
  const copyLink = async () => {
    const copied = await copyText(window.location.href);
    notify(copied ? "The link is copied. Everybody who has it can read this run." : "Copying is blocked in this browser.");
  };

  return (
    <div className="space-y-3 print:hidden">
      <div className="flex flex-wrap items-center gap-2">
        {own && canContinue && (
          <Link to={`/research/new?continue=${job.id}`} className={buttonClasses("secondary", "sm")}>
            <MessageCircleQuestionMark aria-hidden="true" className="size-4" />
            Ask further questions
          </Link>
        )}
        <Link to={`/research/new?from=${job.id}`} className={buttonClasses("secondary", "sm")}>
          <CopyPlus aria-hidden="true" className="size-4" />
          New run from this
        </Link>
        <Button variant="secondary" size="sm" onClick={() => void copyLink()}>
          <Link2 aria-hidden="true" className="size-4" />
          Copy link
        </Button>
        {own && (
          <>
            <Button variant="secondary" size="sm" onClick={() => void pin()} disabled={busy}>
              {own.pinned ? <PinOff aria-hidden="true" className="size-4" /> : <Pin aria-hidden="true" className="size-4" />}
              {own.pinned ? "Unpin" : "Pin"}
            </Button>
            {(projects.data?.length ?? 0) > 0 && (
              <Button variant="secondary" size="sm" onClick={() => setDialog("move")}>
                <FolderInput aria-hidden="true" className="size-4" />
                Move
              </Button>
            )}
            <Button variant="danger" size="sm" onClick={() => setDialog("delete")}>
              <Trash aria-hidden="true" className="size-4" />
              Delete
            </Button>
          </>
        )}
      </div>
      <p className="text-sm leading-5 text-fg-muted">
        {own ? (
          <>
            {project && (
              <>
                In the project{" "}
                <Link to={`/projects/${project.id}`} className="font-medium text-fg hover:underline">
                  {project.name}
                </Link>
                .{" "}
              </>
            )}
            {own.pinned
              ? "Pinned: it does not expire."
              : own.expires_at && `It will be deleted on ${formatDate(own.expires_at)}, unless you pin it.`}
          </>
        ) : (
          "This run belongs to another workspace, so you can read it but not change it."
        )}
      </p>
      {error && <ErrorNotice error={error} />}
      <MoveRuns
        runs={dialog === "move" ? [job.id] : null}
        current={own?.project_id ?? null}
        projects={projects.data ?? []}
        onClose={() => setDialog(null)}
        onMoved={() => void moved()}
      />
      <DeleteRuns
        runs={dialog === "delete" ? [job] : null}
        onClose={() => setDialog(null)}
        onDeleted={() => {
          projects.refresh();
          void navigate("/research", { replace: true });
        }}
      />
    </div>
  );
}

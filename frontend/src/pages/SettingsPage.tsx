import { Download, FolderOpen, Trash } from "lucide-react";
import { useId, useState, type ReactNode } from "react";
import { useNavigate } from "react-router";
import { Alert } from "../components/ui/Alert";
import { Button } from "../components/ui/Button";
import { ConfirmDialog } from "../components/ui/ConfirmDialog";
import { Dialog } from "../components/ui/Dialog";
import { TextField } from "../components/ui/Field";
import { useNotice } from "../components/ui/noticeContext";
import { Page } from "../components/ui/Page";
import { PageHeader } from "../components/ui/PageHeader";
import { Resourceful } from "../components/ui/Resourceful";
import { sheetClasses } from "../components/ui/styles";
import { useMeta } from "../hooks/metaContext";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { useResource } from "../hooks/useResource";
import { api } from "../lib/api";
import { saveFile } from "../lib/saveFile";
import { findKey, newKey, recoveryFile, workspaceKey } from "../lib/workspaceKey";

function Setting({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  return (
    <section aria-label={title} className="grid gap-x-8 gap-y-3 px-5 py-6 sm:px-8 md:grid-cols-[13rem_minmax(0,1fr)]">
      <h2 className="text-base font-bold">{title}</h2>
      <div className="min-w-0 space-y-4">
        <div className="max-w-[65ch] space-y-2 text-sm leading-6 text-fg-muted">{children}</div>
        {action}
      </div>
    </section>
  );
}

/** Opens the workspace of a recovery file in this browser. */
function OpenWorkspace({ open, onClose }: { open: boolean; onClose: () => void }) {
  const fileId = useId();
  const notify = useNotice();
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);

  const use = (content: string) => {
    const key = findKey(content);
    if (!key) return setError("There is no workspace key in this text.");
    if (key === workspaceKey.get()) return setError("This workspace is already open.");
    // The whole workspace is mounted again, this page with it.
    workspaceKey.replace(key);
    notify("The workspace is open in this browser.");
  };

  return (
    <Dialog
      open={open}
      onClose={() => {
        setText("");
        setError(null);
        onClose();
      }}
      title="Open another workspace"
    >
      <form
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          use(text);
        }}
        className="space-y-4"
      >
        <Alert tone="warning">
          This browser forgets the workspace that is open now. Save its recovery file first if you want to come back.
        </Alert>
        <div>
          <label htmlFor={fileId} className="text-sm font-semibold">
            Recovery file
          </label>
          <input
            id={fileId}
            type="file"
            accept=".txt,text/plain"
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) void file.slice(0, 10_000).text().then(use);
            }}
            className="mt-1.5 block w-full text-sm file:mr-3 file:h-9 file:cursor-pointer file:rounded-md file:border file:border-solid file:border-line-strong file:bg-surface file:px-3 file:font-medium file:text-fg"
          />
        </div>
        <TextField label="Or paste the key" value={text} onChange={setText} error={error} />
        <div className="flex justify-end">
          <Button type="submit" disabled={!text.trim()}>
            Open workspace
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

export default function SettingsPage() {
  useDocumentTitle("Settings");
  const navigate = useNavigate();
  const notify = useNotice();
  const { meta } = useMeta();
  const workspace = useResource(api.workspace);
  const [dialog, setDialog] = useState<"open" | "delete" | null>(null);

  const save = () => {
    saveFile("research-team-recovery.txt", recoveryFile(workspaceKey.get(), window.location.origin));
    notify("The recovery file is in your downloads. Keep it in a safe place.");
  };
  const remove = async () => {
    await api.deleteWorkspace();
    void navigate("/workspace", { replace: true });
    workspaceKey.replace(newKey());
    notify("The workspace is deleted. This browser has a new, empty one.");
  };

  return (
    <Page>
      <PageHeader title="Settings" />
      {meta?.persistence === "ephemeral" && (
        <Alert tone="warning" title="This server keeps nothing for long">
          It has no permanent storage, so the workspace is lost when it restarts.
        </Alert>
      )}
      <div className={`${sheetClasses} divide-y divide-line`}>
        <Setting
          title="Your workspace"
          action={
            <div className="flex flex-wrap gap-2">
              <Button onClick={save}>
                <Download aria-hidden="true" className="size-4" />
                Save recovery file
              </Button>
              <Button variant="secondary" onClick={() => setDialog("open")}>
                <FolderOpen aria-hidden="true" className="size-4" />
                Open another workspace
              </Button>
            </div>
          }
        >
          <p>
            There is no account. This browser holds a secret key, and whoever has the key has the workspace. The server
            stores only a fingerprint of it, so nobody can send you a lost key again.
          </p>
          <p>
            The recovery file contains the key. Save it to open the workspace on another device, or after the data of
            this browser was cleared.
          </p>
          {!workspaceKey.isPersistent() && (
            <p className="font-semibold text-warning">
              This browser does not store data for the site, so the key is gone when you close the tab.
            </p>
          )}
        </Setting>

        <Setting title="What is kept">
          <Resourceful resource={workspace} name="the limits">
            {(facts) => (
              <ul className="list-disc space-y-1 pl-5 marker:text-accent">
                <li>Runs are deleted after {facts.run_retention_days} days, unless they are pinned.</li>
                <li>
                  {facts.pinned_runs} of {facts.max_pinned_runs} pins and {facts.projects} of {facts.max_projects}{" "}
                  projects are in use.
                </li>
                <li>
                  A workspace that nobody opens for {facts.idle_days} days is deleted, with everything in it.
                </li>
                <li>Everybody who has the link of a run can read it.</li>
                <li>
                  Somebody who asks exactly the same soon after you gets a copy of the report. Your projects and your
                  list of runs are never shown to anybody else.
                </li>
              </ul>
            )}
          </Resourceful>
        </Setting>

        <Setting
          title="Delete everything"
          action={
            <Button variant="danger" onClick={() => setDialog("delete")} disabled={workspace.data?.exists === false}>
              <Trash aria-hidden="true" className="size-4" />
              Delete workspace
            </Button>
          }
        >
          <p>
            {workspace.data?.exists === false
              ? "The server has stored nothing under your key yet."
              : "Deletes all runs, reports, projects and the team settings from the server."}
          </p>
        </Setting>
      </div>

      <OpenWorkspace open={dialog === "open"} onClose={() => setDialog(null)} />
      <ConfirmDialog
        open={dialog === "delete"}
        onClose={() => setDialog(null)}
        title="Delete the workspace?"
        action="Delete everything"
        onConfirm={remove}
      >
        <p>
          All your runs with their reports, your projects and your team settings are deleted, also for people who have a
          link. Runs at work are stopped. This cannot be undone.
        </p>
      </ConfirmDialog>
    </Page>
  );
}

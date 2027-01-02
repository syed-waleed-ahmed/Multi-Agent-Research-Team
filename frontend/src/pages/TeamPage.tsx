import { useState } from "react";
import { ErrorNotice } from "../components/research/ErrorNotice";
import { TeamFields } from "../components/team/TeamFields";
import { Button } from "../components/ui/Button";
import { useNotice } from "../components/ui/noticeContext";
import { Page } from "../components/ui/Page";
import { PageHeader } from "../components/ui/PageHeader";
import { Resourceful } from "../components/ui/Resourceful";
import { Spinner } from "../components/ui/Spinner";
import { sheetClasses } from "../components/ui/styles";
import { useMeta } from "../hooks/metaContext";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { useResource } from "../hooks/useResource";
import { api, toApiError, type ApiError } from "../lib/api";
import { STANDARD_TEAM, hasTeamErrors, teamDifferences, teamErrors, toTeam, toTeamDraft } from "../lib/draft";
import type { AgentOut, Team } from "../lib/types";

const same = (a: Team, b: Team) => JSON.stringify(a) === JSON.stringify(b);

function TeamForm({ saved, agents, onSaved }: { saved: Team; agents: readonly AgentOut[]; onSaved: (team: Team) => void }) {
  const notify = useNotice();
  const [draft, setDraft] = useState(() => toTeamDraft(saved));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [attempted, setAttempted] = useState(false);
  const errors = teamErrors(draft);
  const team = toTeam(draft);
  const changed = !same(team, toTeam(toTeamDraft(saved)));

  const save = async () => {
    setAttempted(true);
    if (hasTeamErrors(errors)) return;
    setBusy(true);
    setError(null);
    try {
      const stored = await api.saveTeam(team);
      // The server writes the sites in one way, e.g. without "https://".
      setDraft(toTeamDraft(stored));
      onSaved(stored);
      notify("The team is saved. New runs start with it.");
    } catch (caught) {
      setError(toApiError(caught));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form
      noValidate
      aria-label="Team"
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
      className={sheetClasses}
    >
      <div className="p-5 sm:p-8">
        <TeamFields
          agents={agents}
          draft={draft}
          errors={attempted ? errors : { ...errors, researchers: [] }}
          onChange={(part) => setDraft((current) => ({ ...current, ...part }))}
        />
      </div>
      {error && <ErrorNotice error={error} className="mx-5 mb-5 sm:mx-8" />}
      <div className="sticky bottom-0 flex flex-wrap items-center gap-2 border-t border-line bg-surface px-5 py-3 sm:px-8">
        <p role="status" className="text-sm text-fg-muted max-sm:basis-full sm:mr-auto">
          {changed ? "Not saved yet." : "Saved."}
        </p>
        <Button
          variant="ghost"
          className="max-sm:order-1"
          disabled={busy || teamDifferences(team).length === 0}
          onClick={() => setDraft(toTeamDraft(STANDARD_TEAM))}
        >
          Use the standard team
        </Button>
        <Button type="submit" disabled={busy || !changed}>
          {busy && <Spinner />}
          Save
        </Button>
      </div>
    </form>
  );
}

/** What the visitor has changed about the team, for every new run. */
export default function TeamPage() {
  useDocumentTitle("Team");
  const { meta } = useMeta();
  const team = useResource(api.team);
  return (
    <Page>
      <PageHeader title="Team">
        The agents work in this order, and each one sees only what it needs. What you change here applies to every new
        run; a single run can still differ.
      </PageHeader>
      <Resourceful resource={team} name="your team">
        {(saved) => meta && <TeamForm saved={saved} agents={meta.agents} onSaved={(next) => team.update(() => next)} />}
      </Resourceful>
    </Page>
  );
}

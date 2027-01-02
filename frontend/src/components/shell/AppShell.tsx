import { Menu, Plus } from "lucide-react";
import { Suspense, useMemo, useState, useSyncExternalStore } from "react";
import { Link, Outlet, ScrollRestoration, useLocation } from "react-router";
import { useClaimedHistory } from "../../hooks/useClaimedHistory";
import { useInterval } from "../../hooks/useInterval";
import { usePageFocus } from "../../hooks/usePageFocus";
import { useResource } from "../../hooks/useResource";
import { useUsage } from "../../hooks/useUsage";
import { api } from "../../lib/api";
import { workspaceKey } from "../../lib/workspaceKey";
import { LogoMark } from "../layout/LogoMark";
import { PageFallback } from "../layout/PageFallback";
import { ServerStatusBanner } from "../layout/ServerStatusBanner";
import { SkipLink } from "../layout/SkipLink";
import { Dialog } from "../ui/Dialog";
import { Notices } from "../ui/Notices";
import { buttonClasses } from "../ui/styles";
import { Navigation } from "./Navigation";
import { WorkspaceContext } from "./workspaceContext";

/** On small screens the navigation opens over the page. */
function TopBar() {
  const { key } = useLocation();
  // The menu belongs to the page it was opened on, so following a link closes it.
  const [openOn, setOpenOn] = useState<string | null>(null);

  return (
    <header className="sticky top-0 z-40 flex h-14 items-center gap-2 border-b border-line bg-page px-3 lg:hidden print:hidden">
      <button
        type="button"
        aria-label="Open menu"
        aria-haspopup="dialog"
        onClick={() => setOpenOn(key)}
        className={buttonClasses("ghost", "icon")}
      >
        <Menu aria-hidden="true" className="size-5" />
      </button>
      <Link to="/workspace" className="flex min-w-0 items-center gap-2 rounded-[3px] text-[0.9375rem] font-bold">
        <LogoMark className="size-6" />
        <span className="truncate">Research Team</span>
      </Link>
      <Link to="/research/new" aria-label="New research" className={buttonClasses("primary", "icon", "ml-auto")}>
        <Plus aria-hidden="true" className="size-5" />
      </Link>
      <Dialog open={openOn === key} onClose={() => setOpenOn(null)} title="Menu" place="left">
        <div className="-mx-5 -my-4">
          <Navigation />
        </div>
      </Dialog>
    </header>
  );
}

/** How often the projects are loaded again while one of their runs is at work. */
const LIVE_MS = 10_000;

/** One workspace on screen. Mounted again when the visitor opens another one. */
function Workspace() {
  const mainRef = usePageFocus();
  const ready = useClaimedHistory();
  const projects = useResource(ready ? api.projects : null);
  const usage = useUsage();
  // The list says how many runs of a project are at work.
  const atWork = projects.data?.some((project) => project.active_runs > 0) ?? false;
  useInterval(projects.refresh, atWork ? LIVE_MS : null);
  const shared = useMemo(() => ({ projects, usage }), [projects, usage]);

  return (
    <WorkspaceContext.Provider value={shared}>
      <div className="min-h-dvh lg:grid lg:grid-cols-[15rem_minmax(0,1fr)]">
        <div className="sticky top-0 hidden h-dvh overflow-y-auto border-r border-line lg:block print:hidden">
          <Navigation />
        </div>
        <div className="flex min-w-0 flex-col">
          <TopBar />
          <ServerStatusBanner />
          <main ref={mainRef} id="main" tabIndex={-1} className="flex-1 focus:outline-none">
            <Suspense fallback={<PageFallback />}>{ready ? <Outlet /> : <PageFallback />}</Suspense>
          </main>
        </div>
      </div>
    </WorkspaceContext.Provider>
  );
}

/** The workspace: everything that belongs to the key in this browser. */
export default function AppShell() {
  const key = useSyncExternalStore(workspaceKey.subscribe, workspaceKey.get, workspaceKey.get);
  return (
    <Notices>
      <SkipLink />
      <Workspace key={key} />
      <ScrollRestoration />
    </Notices>
  );
}

import { createContext, useContext } from "react";
import type { Resource } from "../../hooks/useResource";
import type { UsageState } from "../../hooks/useUsage";
import type { ProjectOut } from "../../lib/types";

export interface WorkspaceState {
  /** The projects, the one that was used last first. */
  projects: Resource<ProjectOut[]>;
  usage: UsageState;
}

export const WorkspaceContext = createContext<WorkspaceState | null>(null);

/** What every screen of the workspace shares. */
export function useWorkspace(): WorkspaceState {
  const value = useContext(WorkspaceContext);
  if (!value) throw new Error("useWorkspace must be used inside <AppShell>");
  return value;
}

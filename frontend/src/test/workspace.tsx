import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { WorkspaceContext } from "../components/shell/workspaceContext";
import type { Resource } from "../hooks/useResource";
import type { ProjectOut } from "../lib/types";

/** A resource that is loaded and never changes. */
export function loaded<T>(data: T): Resource<T> {
  return { data, error: null, loading: false, refresh: () => undefined, update: () => undefined };
}

/** What a screen finds around it in the app. */
export function InWorkspace({ children, projects = [], at = "/" }: { children: ReactNode; projects?: ProjectOut[]; at?: string }) {
  return (
    <MemoryRouter initialEntries={[at]}>
      <WorkspaceContext.Provider
        value={{ projects: loaded(projects), usage: { usage: null, error: null, refresh: () => undefined } }}
      >
        {children}
      </WorkspaceContext.Provider>
    </MemoryRouter>
  );
}

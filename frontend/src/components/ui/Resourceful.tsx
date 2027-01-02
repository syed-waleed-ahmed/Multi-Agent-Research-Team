import { RefreshCw } from "lucide-react";
import type { ReactNode } from "react";
import type { Resource } from "../../hooks/useResource";
import { ErrorNotice } from "../research/ErrorNotice";
import { Button } from "./Button";
import { Skeleton } from "./Skeleton";

interface ResourcefulProps<T> {
  resource: Resource<T>;
  /** What is loading, for screen readers: "Loading projects…". */
  name: string;
  children: (data: T) => ReactNode;
}

/** Data with its loading and error states; older data stays visible under an error. */
export function Resourceful<T>({ resource, name, children }: ResourcefulProps<T>) {
  const { data, error, refresh } = resource;
  return (
    <>
      {error && (
        <ErrorNotice
          error={error}
          className="mb-4"
          actions={
            <Button variant="secondary" size="sm" onClick={refresh}>
              <RefreshCw aria-hidden="true" className="size-4" />
              Try again
            </Button>
          }
        />
      )}
      {data !== null
        ? children(data)
        : !error && (
            <div aria-busy="true" className="space-y-2">
              <span className="sr-only">Loading {name}…</span>
              <Skeleton className="h-14" />
              <Skeleton className="h-14" />
              <Skeleton className="h-14" />
            </div>
          )}
    </>
  );
}

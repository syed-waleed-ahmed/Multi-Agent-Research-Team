/**
 * Runs that this browser started before it had a workspace (versions up to 2.3 kept them in
 * localStorage). Runs with an owner token are moved into the workspace on the next visit; the
 * others, which another visitor's identical request had answered, stay listed until removed.
 */
import { browserStorage, safeGet, safeSet, type StorageProvider } from "./storage";

export interface HistoryEntry {
  id: string;
  topic: string;
  created_at: string;
  /** Proves who started the run; null when this browser did not, or after it was used. */
  owner_token: string | null;
}

export const HISTORY_KEY = "mart:research-history:v1";

const JOB_ID = /^[0-9a-f]{32}$/;

function sanitizeEntry(value: unknown): HistoryEntry | null {
  if (typeof value !== "object" || value === null) return null;
  const { id, topic, created_at: createdAt, owner_token: token } = value as Record<string, unknown>;
  if (typeof id !== "string" || !JOB_ID.test(id)) return null;
  if (typeof topic !== "string" || typeof createdAt !== "string") return null;
  return {
    id,
    topic: topic.slice(0, 2000),
    created_at: createdAt,
    owner_token: typeof token === "string" && token ? token : null,
  };
}

/** Parse stored JSON defensively: corrupt or foreign data yields an empty list. */
export function parseHistory(raw: string | null): HistoryEntry[] {
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw ?? "[]");
  } catch {
    return [];
  }
  if (!Array.isArray(parsed)) return [];
  const entries = new Map<string, HistoryEntry>();
  for (const item of parsed) {
    const entry = sanitizeEntry(item);
    if (entry && !entries.has(entry.id)) entries.set(entry.id, entry);
  }
  return [...entries.values()];
}

export interface HistoryStore {
  getSnapshot: () => readonly HistoryEntry[];
  subscribe: (listener: () => void) => () => void;
  remove: (id: string) => void;
  /** After an attempt to move `tried` runs: `moved` ones leave, and no token is sent twice. */
  settle: (tried: readonly string[], moved: readonly string[]) => void;
}

export function createHistoryStore(provider: StorageProvider = browserStorage): HistoryStore {
  let entries: readonly HistoryEntry[] = parseHistory(safeGet(provider, HISTORY_KEY));
  const listeners = new Set<() => void>();

  const emit = () => {
    for (const listener of listeners) listener();
  };

  /** Change the list as stored now: another tab may have written since this one last read it. */
  const change = (edit: (stored: HistoryEntry[]) => HistoryEntry[]) => {
    entries = edit(parseHistory(safeGet(provider, HISTORY_KEY)));
    safeSet(provider, HISTORY_KEY, JSON.stringify(entries));
    emit();
  };

  const onStorage = (event: StorageEvent) => {
    if (event.key !== HISTORY_KEY && event.key !== null) return;
    entries = parseHistory(safeGet(provider, HISTORY_KEY));
    emit();
  };

  return {
    getSnapshot: () => entries,

    subscribe(listener) {
      listeners.add(listener);
      if (listeners.size === 1) window.addEventListener("storage", onStorage);
      return () => {
        listeners.delete(listener);
        if (listeners.size === 0) window.removeEventListener("storage", onStorage);
      };
    },

    remove(id) {
      change((stored) => stored.filter((entry) => entry.id !== id));
    },

    settle(tried, moved) {
      change((stored) =>
        stored
          .filter((entry) => !moved.includes(entry.id))
          .map((entry) => (tried.includes(entry.id) ? { ...entry, owner_token: null } : entry)),
      );
    },
  };
}

export const historyStore = createHistoryStore();

/**
 * The key of the visitor's workspace: 32 random bytes that only this browser and the
 * visitor's recovery file know. The server stores a hash of it, so a lost key cannot be
 * replaced. When storage is unavailable the key lasts until the tab is closed.
 */
import { browserStorage, safeGet, safeSet, type StorageProvider } from "./storage";

export const WORKSPACE_KEY = "mart:workspace-key:v1";

const VALID = /^[A-Za-z0-9_-]{43}$/;

export function newKey(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(32));
  return btoa(String.fromCharCode(...bytes))
    .replaceAll("+", "-")
    .replaceAll("/", "_")
    .replace(/=+$/, "");
}

/** The key in a text that a visitor pasted or opened, such as a recovery file; null if there is none. */
export function findKey(text: string): string | null {
  return text.split(/[^A-Za-z0-9_-]+/).find((word) => VALID.test(word)) ?? null;
}

export interface WorkspaceKeyStore {
  /** The key, made when it is first needed. */
  get: () => string;
  /** Open another workspace, or with a new key an empty one. */
  replace: (key: string) => void;
  subscribe: (listener: () => void) => () => void;
  /** Whether the key survives closing the tab. */
  isPersistent: () => boolean;
}

export function createKeyStore(provider: StorageProvider = browserStorage): WorkspaceKeyStore {
  let key: string | null = null;
  let persistent = true;
  const listeners = new Set<() => void>();

  const save = (next: string) => {
    key = next;
    persistent = safeSet(provider, WORKSPACE_KEY, next);
  };

  const onStorage = (event: StorageEvent) => {
    if (event.key !== WORKSPACE_KEY && event.key !== null) return;
    for (const listener of listeners) listener();
  };

  return {
    get() {
      // Another tab may have opened a different workspace since.
      const stored = safeGet(provider, WORKSPACE_KEY);
      if (stored && VALID.test(stored)) key = stored;
      else if (key === null || persistent) save(key ?? newKey());
      return key as string;
    },

    replace(next) {
      if (!VALID.test(next)) throw new Error("not a workspace key");
      save(next);
      for (const listener of listeners) listener();
    },

    subscribe(listener) {
      listeners.add(listener);
      if (listeners.size === 1) window.addEventListener("storage", onStorage);
      return () => {
        listeners.delete(listener);
        if (listeners.size === 0) window.removeEventListener("storage", onStorage);
      };
    },

    isPersistent: () => persistent,
  };
}

export const workspaceKey = createKeyStore();

/** What the recovery file says; `findKey` reads it back. */
export function recoveryFile(key: string, site: string): string {
  return [
    "Recovery file of a workspace of the Multi-Agent Research Team",
    "",
    `Site: ${site}`,
    `Key:  ${key}`,
    "",
    "Whoever has this key can read, change and delete everything in the workspace.",
    "To open it in another browser, go to Settings on the site and choose this file.",
    "",
  ].join("\n");
}

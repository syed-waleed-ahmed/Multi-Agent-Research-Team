import { describe, expect, it, vi } from "vitest";
import { MemoryStorage } from "../test/storage";
import { WORKSPACE_KEY, createKeyStore, findKey, newKey, recoveryFile } from "./workspaceKey";

describe("the key of the workspace", () => {
  it("is made once and kept", () => {
    const storage = new MemoryStorage();
    const key = createKeyStore(() => storage).get();
    expect(key).toMatch(/^[A-Za-z0-9_-]{43}$/);
    expect(createKeyStore(() => storage).get()).toBe(key);
    expect(newKey()).not.toBe(key);
  });

  it("follows another tab that opened a different workspace", () => {
    const storage = new MemoryStorage();
    const store = createKeyStore(() => storage);
    store.get();
    const other = newKey();
    storage.setItem(WORKSPACE_KEY, other);
    expect(store.get()).toBe(other);
  });

  it("stays the same for the visit when nothing can be stored", () => {
    const store = createKeyStore(() => null);
    const key = store.get();
    expect(store.get()).toBe(key);
    expect(store.isPersistent()).toBe(false);
  });

  it("tells the page when another workspace is opened, and refuses what is not a key", () => {
    const store = createKeyStore(() => new MemoryStorage());
    const listener = vi.fn();
    store.subscribe(listener);
    const next = newKey();
    store.replace(next);
    expect(listener).toHaveBeenCalledOnce();
    expect(() => store.replace("too short")).toThrow();
  });
});

describe("the recovery file", () => {
  it("gives the key back, also from a pasted line", () => {
    const key = newKey();
    expect(findKey(recoveryFile(key, "https://a-site-with-quite-a-long-name.onrender.com"))).toBe(key);
    expect(findKey(`  Key: ${key}\r\n`)).toBe(key);
    expect(findKey("nothing here")).toBeNull();
  });
});

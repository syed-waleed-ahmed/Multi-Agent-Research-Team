import { describe, expect, it, vi } from "vitest";
import { MemoryStorage } from "../test/storage";
import { HISTORY_KEY, createHistoryStore, parseHistory, type HistoryEntry } from "./history";

const ID_A = "a".repeat(32);
const ID_B = "b".repeat(32);

function entry(id: string, overrides: Partial<HistoryEntry> = {}): HistoryEntry {
  return { id, topic: `Topic ${id.slice(0, 4)}`, created_at: "2026-11-15T10:00:00Z", owner_token: "secret", ...overrides };
}

function storeWith(entries: unknown) {
  const storage = new MemoryStorage();
  storage.setItem(HISTORY_KEY, JSON.stringify(entries));
  return { storage, store: createHistoryStore(() => storage) };
}

describe("the runs of this browser from before the workspace", () => {
  it("reads what an earlier version stored", () => {
    const { store } = storeWith([{ ...entry(ID_A), cached: true }, entry(ID_B, { owner_token: null })]);
    expect(store.getSnapshot()).toEqual([entry(ID_A), entry(ID_B, { owner_token: null })]);
  });

  it("takes moved runs out and sends no token twice", () => {
    const { storage, store } = storeWith([entry(ID_A), entry(ID_B)]);
    const listener = vi.fn();
    store.subscribe(listener);
    store.settle([ID_A, ID_B], [ID_A]);
    expect(store.getSnapshot()).toEqual([entry(ID_B, { owner_token: null })]);
    expect(createHistoryStore(() => storage).getSnapshot()).toEqual(store.getSnapshot());
    expect(listener).toHaveBeenCalledOnce();
  });

  it("does not bring back what another tab has removed", () => {
    const { storage, store } = storeWith([entry(ID_A), entry(ID_B)]);
    createHistoryStore(() => storage).remove(ID_A);
    store.remove(ID_B);
    expect(createHistoryStore(() => storage).getSnapshot()).toEqual([]);
  });

  it("works without storage", () => {
    const store = createHistoryStore(() => {
      throw new Error("blocked");
    });
    expect(store.getSnapshot()).toEqual([]);
    expect(() => store.remove(ID_A)).not.toThrow();
  });
});

describe("parseHistory", () => {
  it("ignores damaged and foreign data", () => {
    expect(parseHistory("not json")).toEqual([]);
    expect(parseHistory('{"id": 1}')).toEqual([]);
    expect(parseHistory(JSON.stringify([null, { id: "x" }, entry(ID_A), entry(ID_A, { topic: "Again" })]))).toEqual([
      entry(ID_A),
    ]);
  });
});

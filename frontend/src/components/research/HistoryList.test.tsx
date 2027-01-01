import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it } from "vitest";
import { historyStore } from "../../lib/history";
import { HistoryList } from "./HistoryList";

const ID = "a".repeat(32);

beforeEach(() => {
  for (const { id } of historyStore.getSnapshot()) historyStore.remove(id);
  historyStore.upsert({ id: ID, topic: "A running job", created_at: "2026-11-15T10:00:00Z", owner_token: "secret" });
});

describe("HistoryList", () => {
  it("offers to undo a removal, which would otherwise lose the token that cancels the run", () => {
    render(
      <MemoryRouter>
        <HistoryList />
      </MemoryRouter>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Remove “A running job” from your history" }));
    expect(historyStore.getSnapshot()).toEqual([]);
    expect(screen.getByRole("status")).toHaveTextContent("Removed “A running job”");

    const undo = screen.getByRole("button", { name: "Undo" });
    expect(undo).toHaveFocus();
    fireEvent.click(undo);
    expect(historyStore.getSnapshot()[0]?.owner_token).toBe("secret");
    expect(screen.queryByRole("button", { name: "Undo" })).not.toBeInTheDocument();
  });

  it("drops the offer when the run comes back another way", () => {
    render(
      <MemoryRouter>
        <HistoryList />
      </MemoryRouter>,
    );
    const entry = historyStore.getSnapshot()[0]!;
    fireEvent.click(screen.getByRole("button", { name: /^Remove/ }));
    act(() => historyStore.upsert(entry));
    expect(screen.queryByRole("button", { name: "Undo" })).not.toBeInTheDocument();
  });
});

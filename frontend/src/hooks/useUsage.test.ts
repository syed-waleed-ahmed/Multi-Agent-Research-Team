import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useUsage } from "./useUsage";

afterEach(() => {
  vi.useRealTimers();
});

describe("useUsage", () => {
  it("gets the quota once a sleeping server has woken up", async () => {
    vi.useFakeTimers();
    const fetch = vi
      .fn()
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValueOnce(new Response("", { status: 503 }))
      .mockResolvedValue(new Response(JSON.stringify({ jobs_today: 3 }), { status: 200 }));
    vi.stubGlobal("fetch", fetch);
    const { result, unmount } = renderHook(() => useUsage());

    await act(() => vi.advanceTimersByTimeAsync(100));
    expect(result.current).toMatchObject({ usage: null, error: null });
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(result.current.usage?.jobs_today).toBe(3);
    unmount();
  });

  it("reports an error that waiting does not solve at once", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("", { status: 500 })));
    const { result } = renderHook(() => useUsage());
    await act(() => vi.advanceTimersByTimeAsync(100));
    expect(result.current.error?.status).toBe(500);
  });
});

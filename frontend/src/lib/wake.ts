import { isAbortError, toApiError, type ApiError } from "./api";

/** Keep retrying a sleeping or booting instance for this long before giving up. */
const WAKE_BUDGET_MS = 90_000;
const FIRST_DELAY_MS = 2000;
const MAX_DELAY_MS = 10_000;

/** Gateways answer 502/503/504 (or nothing at all) while a free instance boots. */
function isWakingError(error: ApiError): boolean {
  return error.status === 0 || error.status === 502 || error.status === 503 || error.status === 504;
}

function waitFor(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    const stop = () => {
      window.clearTimeout(timer);
      reject(new DOMException("Aborted", "AbortError"));
    };
    const timer = window.setTimeout(() => {
      signal.removeEventListener("abort", stop);
      resolve();
    }, ms);
    signal.addEventListener("abort", stop, { once: true });
  });
}

/**
 * Run `load`, and run it again while the server looks asleep. Rejects with the last
 * `ApiError`, or with an `AbortError` once `signal` is aborted.
 */
export async function retryWhileWaking<T>(
  load: () => Promise<T>,
  signal: AbortSignal,
  onWaiting?: () => void,
): Promise<T> {
  const deadline = Date.now() + WAKE_BUDGET_MS;
  let delay = FIRST_DELAY_MS;
  for (;;) {
    try {
      return await load();
    } catch (caught) {
      if (isAbortError(caught)) throw caught;
      const error = toApiError(caught);
      if (!isWakingError(error) || Date.now() + delay > deadline) throw error;
      onWaiting?.();
      await waitFor(delay, signal);
      delay = Math.min(Math.round(delay * 1.5), MAX_DELAY_MS);
    }
  }
}

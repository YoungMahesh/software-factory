/**
 * The one stale-profile guard. Every full reload advances the sequence; a response is applied only
 * if the sequence it was started under is still current, so whatever belongs to a previous
 * Modal Profile is dropped, whether its response or only its body arrives late.
 */
export interface StaleGuard {
  current(): number;
  advance(): number;
}

export function createStaleGuard(): StaleGuard {
  let sequence = 0;
  return { current: () => sequence, advance: () => ++sequence };
}

/** GET a list and apply it unless the guard moved on. Failures are logged and leave state as is. */
export async function fetchSlice<T>(
  url: string,
  apply: (data: T) => void,
  guard: StaleGuard,
  startedUnder = guard.current(),
): Promise<void> {
  try {
    const res = await fetch(url, { cache: "no-store" });
    if (res.ok) {
      const data = (await res.json()) as T;
      if (startedUnder === guard.current()) apply(data);
    }
  } catch (err) {
    console.error(`Failed refreshing ${url}:`, err);
  }
}

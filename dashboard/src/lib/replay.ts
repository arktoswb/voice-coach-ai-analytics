// Plays a telemetry session in the website's replay page, as
// integration_docs/REPLAY.md in the website repo describes. The page calls no
// service: this passes it the session's records, then the data it asks for,
// by window messages.

import { getJson, postJson } from "./api";

type ReplayInput = { records: unknown[]; data?: unknown };

// How often to look whether the replay window was closed, to stop listening.
const CLOSED_CHECK_MS = 1000;

// Call it in the click itself, or the browser blocks the window. onError gets
// why a session cannot play, or plays without its data.
export function playSession(pageUrl: string, sessionId: string, onError: (message: string) => void): void {
  const origin = new URL(pageUrl).origin;
  const path = `/replay/sessions/${encodeURIComponent(sessionId)}`;
  // Not noopener: the page posts its messages to its opener.
  const page = window.open(pageUrl);
  if (!page) {
    onError("The browser blocked the replay window. Allow pop-ups for this page.");
    return;
  }
  const report = (failure: unknown) => onError(failure instanceof Error ? failure.message : String(failure));
  const readRecords = async () => (await getJson<{ records: unknown[] }>(path)).records;
  const load = (input: ReplayInput) => page.postMessage({ type: "replay_load", input }, origin);

  // Asked for now, while the page loads. Each later load of the page, as when
  // the viewer refreshes it, reads them again.
  let first: Promise<unknown[]> | null = readRecords();
  // It can fail before the page is ready, which reports it.
  first.catch(() => {});
  // The records of the page's current load, and whether its data was asked for.
  let current: { records: unknown[]; asked: boolean } | null = null;
  let loads = 0;

  const onReady = async () => {
    const mine = ++loads;
    current = null;
    const reading = first ?? readRecords();
    first = null;
    const records = await reading;
    if (mine === loads) {
      current = { records, asked: false };
      load({ records });
    }
  };
  const onNeeds = async (needs: unknown) => {
    const session = current;
    // The page answers each load with the same needs: the data is sent once.
    if (!session || session.asked) {
      return;
    }
    session.asked = true;
    const data = await postJson<unknown>(`${path}/data`, needs);
    if (session === current) {
      load({ records: session.records, data });
    }
  };
  const onMessage = (event: MessageEvent) => {
    if (event.source !== page || event.origin !== origin) {
      return;
    }
    const message = event.data as { type?: unknown; needs?: unknown } | null;
    if (message?.type === "replay_ready") {
      onReady().catch(report);
    } else if (message?.type === "replay_needs") {
      onNeeds(message.needs).catch(report);
    }
  };
  window.addEventListener("message", onMessage);
  const closed = setInterval(() => {
    if (page.closed) {
      clearInterval(closed);
      window.removeEventListener("message", onMessage);
    }
  }, CLOSED_CHECK_MS);
}

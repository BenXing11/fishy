// One check, at most one retry.
//
// This file deliberately touches no browser globals: app.js passes in a real
// fetch and a real sleep, and static/tests.html passes in fakes. That is what
// makes the retry rule testable without a server.
//
// Why a retry exists at all: the deploy host sleeps when nobody is using it. A
// request that arrives while it is waking up comes back as a connection error
// or a 502/503, and the same request usually succeeds a few seconds later.

// A cold start on a small host can take most of a minute, so the browser waits
// far longer than it would for a warm request.
export const CHECK_TIMEOUT_MS = 45000;

// Long enough for the host to finish waking, short enough that nobody thinks
// the app has frozen.
export const RETRY_DELAY_MS = 3000;

// When the wait has gone on long enough to need saying out loud.
export const SLOW_NOTICE_MS = 8000;

/**
 * Should this attempt be tried again?
 *
 * status 0 means the request never reached the server: offline, DNS, a reset
 * connection, or a host that is not answering yet. 502 and 503 are what a
 * waking host returns. Everything else is a real answer, including 429 and
 * 500, and retrying those would only make the person wait for the same result.
 */
export function shouldRetry(status) {
  return status === 0 || status === 502 || status === 503;
}

/**
 * Run one check, retrying once if the first attempt never got an answer.
 *
 * fetchOnce() must return {status, body} and must not throw. It may also set
 * aborted: true when the browser gave up on its own timer. sleep(ms) returns a
 * promise. The result always reports how many attempts were made.
 */
export async function checkMessage({
  fetchOnce,
  sleep,
  retryDelayMs = RETRY_DELAY_MS,
  isCancelled = () => false,
}) {
  const first = await fetchOnce();

  // A request we gave up on has already spent its whole time budget. Waiting
  // again would double the wait without telling the person anything new.
  if (isCancelled() || first.aborted || !shouldRetry(first.status)) {
    return { ...first, attempts: 1 };
  }

  await sleep(retryDelayMs);

  // The person may have pressed Stop while we were waiting. Do not start a
  // second request behind their back.
  if (isCancelled()) {
    return { status: 0, body: null, cancelled: true, attempts: 1 };
  }

  const second = await fetchOnce();
  return { ...second, attempts: 2 };
}

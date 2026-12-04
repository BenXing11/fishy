// The screen history, kept pure so the rules can be tested without a browser.
//
// One rule matters: a waiting screen is replaced by the screen that follows it.
// "Checking" and "Reading" are not places, they are waits, and Back must never
// return to one.

export const ROOT = "home";

/** Add a screen to the stack. Showing the same screen twice does nothing. */
export function pushScreen(stack, name) {
  if (stack[stack.length - 1] === name) {
    return stack.slice();
  }
  return [...stack, name];
}

/** Swap the screen we are on, leaving no trace of it. */
export function replaceScreen(stack, name) {
  const next = stack.slice();
  next[next.length - 1] = name;
  return next;
}

/**
 * The stack as it was at a given history entry.
 *
 * A browser Back event tells us which entry we landed on; everything after it
 * is forward history and no longer exists. A missing or impossible index falls
 * back to the root, so Back can never leave the person on no screen at all.
 */
export function stackAt(stack, index) {
  if (!Number.isInteger(index) || index < 0) {
    return [ROOT];
  }
  if (index >= stack.length) {
    return stack.slice();
  }
  return stack.slice(0, index + 1);
}

/** Is there anywhere to go back to? */
export function canGoBack(stack) {
  return stack.length > 1;
}

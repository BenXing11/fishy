// Turns whatever the network gave us into something safe to render.
//
// The rule: anything we do not fully recognise becomes the fail-safe. A missing
// field, an unknown verdict, a 500, a timeout, or a string where JSON was
// expected must never reach the screen as a verdict - and never, ever as
// looks_fine.

import { stringsFor } from "./i18n.js";

const VERDICTS = ["dont_trust", "be_careful", "looks_fine", "not_sure"];
const LANGUAGES = ["en", "ta"];
const SOURCES = ["rules", "llm", "combined"];

// Mirrors MAX_TEXT_LENGTH in app/schema.py.
const MAX_TEXT_LENGTH = 400;
// Mirrors MAX_ACTION_LENGTH, MIN_FLAGS and MAX_FLAGS in app/schema.py.
const MAX_ACTION_LENGTH = 200;
const MIN_FLAGS = 2;
const MAX_FLAGS = 3;

function isPlainObject(value) {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isText(value) {
  return (
    typeof value === "string" &&
    value.trim().length > 0 &&
    value.length <= MAX_TEXT_LENGTH
  );
}

function cleanAction(value) {
  if (typeof value !== "string") {
    return null;
  }
  const text = value.trim().replace(/\s+/g, " ");
  if (!text || text.length > MAX_ACTION_LENGTH) {
    return null;
  }
  return text;
}

function cleanFlags(value) {
  if (!Array.isArray(value)) {
    return [];
  }
  const flags = [];
  for (const item of value) {
    if (typeof item !== "string") {
      continue;
    }
    const text = item.trim().replace(/\s+/g, " ");
    if (!text || text.length > MAX_TEXT_LENGTH) {
      continue;
    }
    flags.push(text);
    if (flags.length === MAX_FLAGS) {
      break;
    }
  }
  return flags.length >= MIN_FLAGS ? flags : [];
}

export function failSafe(language) {
  const lang = LANGUAGES.includes(language) ? language : "en";
  return {
    kind: "failsafe",
    language: lang,
    message: stringsFor(lang).verdict.failSafe,
  };
}

/**
 * @param {number} httpStatus status code, or 0 for a network error/timeout
 * @param {unknown} body parsed JSON body, or null when there was none
 * @param {string} language the language the user asked for
 * @returns {{kind: "verdict", verdict: string, reason: string, next_step: string,
 *            language: string, source: string, immediate_action: string|null,
 *            red_flags: string[]} | {kind: "failsafe", language: string, message: string}}
 */
export function normalizeResponse(httpStatus, body, language = "en") {
  if (httpStatus !== 200) {
    return failSafe(language);
  }
  if (!isPlainObject(body)) {
    return failSafe(language);
  }
  // The server's own fail-safe: valid, but not a verdict.
  if (body.error === "could_not_check") {
    return failSafe(language);
  }

  const { verdict, reason, next_step: nextStep, language: bodyLanguage, source } = body;

  if (!VERDICTS.includes(verdict)) {
    return failSafe(language);
  }
  if (!isText(reason) || !isText(nextStep)) {
    return failSafe(language);
  }
  if (!LANGUAGES.includes(bodyLanguage)) {
    return failSafe(language);
  }
  if (!SOURCES.includes(source)) {
    return failSafe(language);
  }

  return {
    kind: "verdict",
    verdict,
    reason,
    next_step: nextStep,
    language: bodyLanguage,
    source,
    // Presentation only. A five-key answer from an older server still works.
    immediate_action:
      verdict === "dont_trust" ? cleanAction(body.immediate_action) : null,
    red_flags:
      verdict === "dont_trust" || verdict === "be_careful"
        ? cleanFlags(body.red_flags)
        : [],
  };
}

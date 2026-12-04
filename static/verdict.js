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
 *            language: string, source: string} | {kind: "failsafe", language: string, message: string}}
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
  };
}

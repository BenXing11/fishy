// Fishy? front end. One screen at a time, no framework, no build step.
//
// The message text lives in memory only: never in localStorage, never in the
// URL, never in a log.

import { STRINGS } from "./i18n.js";
import {
  CHECK_TIMEOUT_MS,
  SLOW_NOTICE_MS,
  checkMessage,
} from "./check.js";
import { normalizeResponse } from "./verdict.js";

// Speak is not built yet. Flip it when that slice lands.
const FEATURES = { photo: true, speak: false };

const OCR_TIMEOUT_MS = 30000;
// The server caps the confirm textarea at the same number.
const OCR_MAX_CHARS = 2000;
const PHOTO_MAX_SIDE = 1600;
const PHOTO_QUALITY = 0.85;

const STORAGE_LANGUAGE = "fishy.language";
const STORAGE_SIZE = "fishy.textSize";
const SIZES = ["normal", "large", "xlarge"];
const SCREENS = [
  "home",
  "paste",
  "checking",
  "reading",
  "confirm",
  "problem",
  "verdict",
];

const state = {
  screen: "home",
  language: "en",
  size: "normal",
  message: "",
  result: null,
  checking: false,
  checkingSlow: false,
  photoBusy: false,
  problem: null,
};

const $ = (selector) => document.querySelector(selector);

const screenEls = {
  home: $("#screen-home"),
  paste: $("#screen-paste"),
  checking: $("#screen-checking"),
  reading: $("#screen-reading"),
  confirm: $("#screen-confirm"),
  problem: $("#screen-problem"),
  verdict: $("#screen-verdict"),
};

const messageInput = $("#message-input");
const pasteForm = $("#paste-form");
const pasteError = $("#paste-error");
const exampleList = $("#example-list");
const checkingText = $("#screen-checking .checking");
const homeHeading = $("#home-heading");
const verdictHeading = $("#verdict-heading");
const verdictCard = $("#verdict-card");
const verdictReason = $("#verdict-reason");
const verdictNext = $("#verdict-next");
const reasonBlock = $("#reason-block");
const nextBlock = $("#next-block");
const guarantee = $("#verdict-guarantee");
const familyLink = $("#family-link");
const checkAnother = $("#check-another");
const replayButton = $("#replay");
const voiceNotice = $("#voice-notice");
const icons = Array.from(document.querySelectorAll("#verdict-icon svg"));

const photoInput = $("#photo-input");
const confirmForm = $("#confirm-form");
const confirmText = $("#confirm-text");
const confirmError = $("#confirm-error");
const confirmHeading = $("#confirm-heading");
const problemHeading = $("#problem-heading");
const problemMessage = $("#problem-message");

// ---------------------------------------------------------------- settings

function readSetting(key) {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function writeSetting(key, value) {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // Private mode or a full quota. The app still works, it just forgets.
  }
}

function strings() {
  return STRINGS[state.language] || STRINGS.en;
}

function getPath(source, path) {
  return path
    .split(".")
    .reduce((value, part) => (value == null ? undefined : value[part]), source);
}

// ------------------------------------------------------------------- i18n

function applyLanguage() {
  const copy = strings();
  document.documentElement.lang = state.language;

  document.querySelectorAll("[data-i18n]").forEach((element) => {
    const value = getPath(copy, element.dataset.i18n);
    if (typeof value === "string") {
      element.textContent = value;
    }
  });

  document.querySelectorAll("[data-lang]").forEach((button) => {
    button.setAttribute(
      "aria-pressed",
      String(button.dataset.lang === state.language),
    );
  });

  document.querySelectorAll("[data-size]").forEach((button) => {
    button.setAttribute("aria-label", copy.textSize[button.dataset.size]);
  });

  renderExamples();
  renderProblem();

  // A slow check is announced in the language on screen at the time.
  if (state.screen === "checking" && state.checkingSlow) {
    checkingText.textContent = copy.checkingSlow;
  }
}

function applySize() {
  document.documentElement.dataset.size = state.size;
  document.querySelectorAll("[data-size]").forEach((button) => {
    button.setAttribute("aria-pressed", String(button.dataset.size === state.size));
  });
}

function renderExamples() {
  const copy = strings();
  exampleList.replaceChildren();

  copy.paste.examples.forEach((text, index) => {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "btn btn-secondary btn-block";
    button.textContent = copy.paste.exampleLabels[index];
    button.addEventListener("click", () => {
      messageInput.value = text;
      clearError();
      messageInput.focus();
    });
    item.append(button);
    exampleList.append(item);
  });
}

// ----------------------------------------------------------------- screens

function show(name, { focus = true } = {}) {
  if (state.screen === "verdict" && name !== "verdict") {
    stopSpeech();
  }
  if (state.screen === "checking" && name !== "checking") {
    stopSlowNotice();
  }

  state.screen = name;
  SCREENS.forEach((key) => {
    screenEls[key].hidden = key !== name;
  });

  if (!focus) {
    return;
  }
  if (name === "home") {
    homeHeading.tabIndex = -1;
    homeHeading.focus();
  } else if (name === "paste") {
    messageInput.focus();
  } else if (name === "confirm") {
    confirmHeading.tabIndex = -1;
    confirmHeading.focus();
  } else if (name === "problem") {
    problemHeading.tabIndex = -1;
    problemHeading.focus();
  } else if (name === "verdict") {
    verdictHeading.focus();
  }
}

function showError(message) {
  pasteError.textContent = message;
  pasteError.hidden = false;
}

function clearError() {
  pasteError.textContent = "";
  pasteError.hidden = true;
}

// ------------------------------------------------------------------- check

let slowTimer = 0;

function startSlowNotice() {
  state.checkingSlow = false;
  window.clearTimeout(slowTimer);
  slowTimer = window.setTimeout(() => {
    state.checkingSlow = true;
    if (state.screen === "checking") {
      checkingText.textContent = strings().checkingSlow;
    }
  }, SLOW_NOTICE_MS);
}

function stopSlowNotice() {
  window.clearTimeout(slowTimer);
  slowTimer = 0;
  state.checkingSlow = false;
  checkingText.textContent = strings().checking;
}

function sleep(ms) {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

// One attempt. Never throws: a request that never arrives is status 0.
function fetchOnce(text) {
  return async () => {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), CHECK_TIMEOUT_MS);

    try {
      const response = await fetch("/check", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, language: state.language }),
        signal: controller.signal,
      });
      const body = await response.json().catch(() => null);
      return { status: response.status, body };
    } catch (error) {
      // Aborted means our own 45 second timer ran out, not that the network
      // was down. check.js treats the two differently.
      const aborted = Boolean(error && error.name === "AbortError");
      return { status: 0, body: null, aborted };
    } finally {
      window.clearTimeout(timer);
    }
  };
}

async function runCheck(text) {
  if (state.checking) {
    return;
  }

  const trimmed = text.trim();
  if (!trimmed) {
    // Stay on whichever screen the user is looking at: never move focus to a
    // hidden box.
    if (state.screen === "confirm") {
      confirmError.textContent = strings().paste.empty;
      confirmError.hidden = false;
      confirmText.focus();
    } else {
      showError(strings().paste.empty);
      messageInput.focus();
    }
    return;
  }

  state.checking = true;
  state.message = trimmed;
  show("checking");
  startSlowNotice();

  let outcome = { status: 0, body: null };

  try {
    outcome = await checkMessage({ fetchOnce: fetchOnce(trimmed), sleep });
  } finally {
    stopSlowNotice();
    state.checking = false;
  }

  state.result = normalizeResponse(outcome.status, outcome.body, state.language);
  renderResult();
  show("verdict");
  speakResult();
}

// ------------------------------------------------------------------- photo

function loadImage(file) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const image = new Image();
    image.onload = () => {
      URL.revokeObjectURL(url);
      resolve(image);
    };
    image.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new Error("decode"));
    };
    image.src = url;
  });
}

// Downscale in the browser, then re-encode as JPEG. Drawing the decoded image
// into a canvas bakes in the EXIF orientation, and toBlob writes a fresh JPEG
// with no EXIF at all, so the upload carries no metadata and no location.
async function downscale(file) {
  const image = await loadImage(file);
  const longest = Math.max(image.naturalWidth, image.naturalHeight);
  if (!longest) {
    throw new Error("decode");
  }

  const scale = Math.min(1, PHOTO_MAX_SIDE / longest);
  const width = Math.max(1, Math.round(image.naturalWidth * scale));
  const height = Math.max(1, Math.round(image.naturalHeight * scale));

  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext("2d");
  if (!context) {
    throw new Error("decode");
  }
  context.drawImage(image, 0, 0, width, height);

  return new Promise((resolve) => {
    canvas.toBlob((blob) => resolve(blob), "image/jpeg", PHOTO_QUALITY);
  });
}

async function uploadPhoto(blob) {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), OCR_TIMEOUT_MS);

  try {
    const form = new FormData();
    form.append("file", blob, "photo.jpg");

    const response = await fetch("/ocr", {
      method: "POST",
      body: form,
      signal: controller.signal,
    });

    const body = await response.json().catch(() => null);

    if (response.status === 200 && body && typeof body.text === "string") {
      return { kind: "text", text: body.text };
    }
    const code =
      body && typeof body.error === "string" ? body.error : "unreadable";
    return { kind: "error", code };
  } catch (error) {
    const aborted = error && error.name === "AbortError";
    return { kind: "error", code: aborted ? "timeout" : "network" };
  } finally {
    window.clearTimeout(timer);
  }
}

function photoMessage(problem) {
  const copy = strings();
  if (!problem) {
    return "";
  }
  if (problem.kind === "empty") {
    return copy.photo.emptyRead;
  }
  return copy.photo.errors[problem.code] || copy.photo.errors.unreadable;
}

function renderProblem() {
  if (!state.problem) {
    return;
  }
  problemMessage.textContent = photoMessage(state.problem);
}

function showProblem(problem) {
  state.problem = problem;
  renderProblem();
  show("problem");
}

async function handlePhoto(file) {
  if (!file || state.photoBusy) {
    return;
  }

  state.photoBusy = true;
  state.problem = null;
  show("reading");

  try {
    const blob = await downscale(file);
    if (!blob) {
      showProblem({ kind: "error", code: "decode" });
      return;
    }

    const result = await uploadPhoto(blob);
    if (result.kind === "error") {
      showProblem({ kind: "error", code: result.code });
      return;
    }

    const text = result.text.trim().slice(0, OCR_MAX_CHARS);
    if (text.length < 10) {
      showProblem({ kind: "empty" });
      return;
    }

    confirmText.value = text;
    confirmError.textContent = "";
    confirmError.hidden = true;
    show("confirm");
  } catch {
    showProblem({ kind: "error", code: "decode" });
  } finally {
    state.photoBusy = false;
    photoInput.value = "";
  }
}

// ----------------------------------------------------------------- verdict

function renderResult() {
  const result = state.result;
  if (!result) {
    return;
  }

  const isFailSafe = result.kind === "failsafe";
  const key = isFailSafe ? "failsafe" : result.verdict;
  const copy = STRINGS[result.language] || STRINGS.en;

  verdictCard.dataset.verdict = key;
  icons.forEach((icon) => {
    icon.classList.toggle("is-active", icon.dataset.icon === key);
  });

  if (isFailSafe) {
    verdictHeading.textContent = result.message;
    verdictReason.textContent = "";
    verdictNext.textContent = "";
    reasonBlock.hidden = true;
    nextBlock.hidden = true;
    guarantee.hidden = true;
    familyLink.hidden = true;
  } else {
    verdictHeading.textContent = copy.verdict.labels[key];
    verdictReason.textContent = result.reason;
    verdictNext.textContent = result.next_step;
    reasonBlock.hidden = false;
    nextBlock.hidden = false;
    guarantee.hidden = key !== "looks_fine";

    const isDontTrust = key === "dont_trust";
    familyLink.hidden = !isDontTrust;
    if (isDontTrust) {
      familyLink.href = familyUrl(state.message, result.language);
    }
  }

  checkAnother.hidden = key === "dont_trust";
  replayButton.hidden = false;
  voiceNotice.hidden = true;
}

function familyUrl(text, language) {
  const copy = STRINGS[language] || STRINGS.en;
  const short = text.length > 300 ? `${text.slice(0, 297)}...` : text;
  const message = copy.familyMessage.replace("{text}", short);
  return `https://wa.me/?text=${encodeURIComponent(message)}`;
}

// ------------------------------------------------------------------- voice

function loadVoices() {
  return new Promise((resolve) => {
    const synth = window.speechSynthesis;
    if (synth.getVoices().length > 0) {
      resolve(synth.getVoices());
      return;
    }

    let settled = false;
    const finish = () => {
      if (settled) {
        return;
      }
      settled = true;
      synth.removeEventListener("voiceschanged", finish);
      resolve(synth.getVoices());
    };

    synth.addEventListener("voiceschanged", finish);
    window.setTimeout(finish, 1500);
  });
}

function pickVoice(voices, langTag) {
  const wanted = langTag.toLowerCase();
  const primary = wanted.split("-")[0];
  const normalise = (voice) =>
    String(voice.lang || "").toLowerCase().replace("_", "-");

  return (
    voices.find((voice) => normalise(voice) === wanted) ||
    voices.find((voice) => normalise(voice).split("-")[0] === primary) ||
    null
  );
}

async function speakResult() {
  const result = state.result;
  if (!result) {
    return;
  }

  if (!("speechSynthesis" in window)) {
    showVoiceNotice(result.language);
    return;
  }

  const langTag = result.language === "ta" ? "ta-IN" : "en-IN";
  const copy = STRINGS[result.language] || STRINGS.en;
  const text =
    result.kind === "failsafe"
      ? result.message
      : `${copy.verdict.labels[result.verdict]}. ${result.reason}. ${result.next_step}.`;

  const voices = await loadVoices();
  const voice = pickVoice(voices, langTag);

  if (!voice) {
    showVoiceNotice(result.language);
    return;
  }

  hideVoiceNotice();
  window.speechSynthesis.cancel();

  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = langTag;
  utterance.voice = voice;
  utterance.rate = 0.95;
  window.speechSynthesis.speak(utterance);
}

function showVoiceNotice(language) {
  const copy = STRINGS[language] || STRINGS.en;
  voiceNotice.textContent = copy.verdict.voiceUnavailable;
  voiceNotice.hidden = false;
  replayButton.hidden = true;
}

function hideVoiceNotice() {
  voiceNotice.hidden = true;
}

function stopSpeech() {
  if ("speechSynthesis" in window) {
    window.speechSynthesis.cancel();
  }
}

// ------------------------------------------------------------------ events

function setLanguage(language) {
  if (language !== "en" && language !== "ta") {
    return;
  }
  if (language === state.language) {
    return;
  }

  state.language = language;
  writeSetting(STORAGE_LANGUAGE, language);
  applyLanguage();

  // The verdict is language-specific, so ask again with the same text.
  if (state.screen === "verdict" && state.message) {
    runCheck(state.message);
  }
}

function setSize(size) {
  if (!SIZES.includes(size)) {
    return;
  }
  state.size = size;
  writeSetting(STORAGE_SIZE, size);
  applySize();
}

function wireEvents() {
  document.querySelectorAll("[data-lang]").forEach((button) => {
    button.addEventListener("click", () => setLanguage(button.dataset.lang));
  });

  document.querySelectorAll("[data-size]").forEach((button) => {
    button.addEventListener("click", () => setSize(button.dataset.size));
  });

  $("#go-paste").addEventListener("click", () => show("paste"));

  $("#go-photo").addEventListener("click", () => photoInput.click());

  photoInput.addEventListener("change", () => {
    handlePhoto(photoInput.files && photoInput.files[0]);
  });

  $("#paste-back").addEventListener("click", () => show("home"));

  pasteForm.addEventListener("submit", (event) => {
    event.preventDefault();
    runCheck(messageInput.value);
  });

  messageInput.addEventListener("input", clearError);

  confirmForm.addEventListener("submit", (event) => {
    event.preventDefault();
    runCheck(confirmText.value);
  });

  confirmText.addEventListener("input", () => {
    confirmError.textContent = "";
    confirmError.hidden = true;
  });

  $("#confirm-back").addEventListener("click", () => show("home"));

  $("#photo-retry").addEventListener("click", () => photoInput.click());

  $("#photo-to-paste").addEventListener("click", () => show("paste"));

  checkAnother.addEventListener("click", () => {
    messageInput.value = "";
    state.message = "";
    state.result = null;
    clearError();
    show("paste");
  });

  replayButton.addEventListener("click", speakResult);

  window.addEventListener("pagehide", stopSpeech);
}

// -------------------------------------------------------------------- init

function warmUp() {
  // The deploy host sleeps when it is idle, and the service worker can serve
  // this page from cache, so the first network request may be the check
  // itself. Ask for /health now, while the person is still reading the first
  // screen. Nothing waits for this and nothing depends on the answer.
  fetch("/health", { cache: "no-store" }).catch(() => {
    // A sleeping host is the normal case, not an error worth showing.
  });
}

function registerServiceWorker() {
  if (!("serviceWorker" in navigator)) {
    return;
  }
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {
      // Offline support is a bonus; the app still works without it.
    });
  });
}

function init() {
  const savedLanguage = readSetting(STORAGE_LANGUAGE);
  if (savedLanguage === "en" || savedLanguage === "ta") {
    state.language = savedLanguage;
  }

  const savedSize = readSetting(STORAGE_SIZE);
  if (SIZES.includes(savedSize)) {
    state.size = savedSize;
  }

  applySize();
  applyLanguage();
  wireEvents();

  $("#go-photo").hidden = !FEATURES.photo;
  $("#go-speak").hidden = !FEATURES.speak;

  show("home", { focus: false });
  warmUp();
  registerServiceWorker();
}

init();

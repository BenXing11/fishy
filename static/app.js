// Fishy? front end. One screen at a time, no framework, no build step.
//
// The message text lives in memory only: never in localStorage, never in the
// URL, never in a log.

import { STRINGS } from "./i18n.js";
import { normalizeResponse } from "./verdict.js";

// Photo and Speak are not built yet. Flip these when their slices land.
const FEATURES = { photo: false, speak: false };

const CHECK_TIMEOUT_MS = 15000;
const STORAGE_LANGUAGE = "fishy.language";
const STORAGE_SIZE = "fishy.textSize";
const SIZES = ["normal", "large", "xlarge"];
const SCREENS = ["home", "paste", "checking", "verdict"];

const state = {
  screen: "home",
  language: "en",
  size: "normal",
  message: "",
  result: null,
  checking: false,
};

const $ = (selector) => document.querySelector(selector);

const screenEls = {
  home: $("#screen-home"),
  paste: $("#screen-paste"),
  checking: $("#screen-checking"),
  verdict: $("#screen-verdict"),
};

const messageInput = $("#message-input");
const pasteForm = $("#paste-form");
const pasteError = $("#paste-error");
const exampleList = $("#example-list");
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

async function runCheck(text) {
  if (state.checking) {
    return;
  }

  const trimmed = text.trim();
  if (!trimmed) {
    showError(strings().paste.empty);
    messageInput.focus();
    return;
  }

  state.checking = true;
  state.message = trimmed;
  show("checking");

  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), CHECK_TIMEOUT_MS);

  let status = 0;
  let body = null;

  try {
    const response = await fetch("/check", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: trimmed, language: state.language }),
      signal: controller.signal,
    });
    status = response.status;
    body = await response.json().catch(() => null);
  } catch {
    status = 0;
    body = null;
  } finally {
    window.clearTimeout(timer);
    state.checking = false;
  }

  state.result = normalizeResponse(status, body, state.language);
  renderResult();
  show("verdict");
  speakResult();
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
  const normalise = (voice) => String(voice.lang || "").toLowerCase().replace("_", "-");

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

  $("#paste-back").addEventListener("click", () => show("home"));

  pasteForm.addEventListener("submit", (event) => {
    event.preventDefault();
    runCheck(messageInput.value);
  });

  messageInput.addEventListener("input", clearError);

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
  registerServiceWorker();
}

init();

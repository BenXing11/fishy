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
import {
  ROOT,
  canGoBack,
  pushScreen,
  replaceScreen,
  stackAt,
} from "./nav.js";
import { voiceActionFor, voiceLanguage, voiceModeForError } from "./voice.js";

// Every path is built now.
const FEATURES = { photo: true, speak: true };

const OCR_TIMEOUT_MS = 30000;
// The confirm textarea and the server both cap the text at this many
// characters. A spoken message is cut to the same length.
const CONFIRM_MAX_CHARS = 2000;
const PASTE_MAX_CHARS = 4000;
// Enough of the original message for the family to recognise it, without a
// WhatsApp link too long to open.
const FAMILY_MAX_CHARS = 300;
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
  "speaking",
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
  confirmOrigin: "photo",
  voiceMode: null,
};

const $ = (selector) => document.querySelector(selector);

const screenEls = {
  home: $("#screen-home"),
  paste: $("#screen-paste"),
  checking: $("#screen-checking"),
  reading: $("#screen-reading"),
  speaking: $("#screen-speaking"),
  confirm: $("#screen-confirm"),
  problem: $("#screen-problem"),
  verdict: $("#screen-verdict"),
};

const messageInput = $("#message-input");
const pasteForm = $("#paste-form");
const pasteError = $("#paste-error");
const exampleList = $("#example-list");
const examplesTitle = $("#examples-title");
const examplesToggle = $("#examples-toggle");
const clipboardButton = $("#paste-clipboard");
const clipboardNote = $("#clipboard-note");
const checkingText = $("#screen-checking .checking");
const checkingStop = $("#checking-stop");
const readingStop = $("#reading-stop");
const problemBack = $("#problem-back");
const speakingHeading = $("#speaking-heading");
const speakingStatus = $("#speaking-status");
const speakingHint = $("#speaking-hint");
const speechLive = $("#speech-live");
const speakingAction = $("#speaking-action");
const speakingBack = $("#speaking-back");
const homeHeading = $("#home-heading");
const pasteHeading = $("#paste-heading");
const verdictHeading = $("#verdict-heading");
const verdictCard = $("#verdict-card");
const verdictReason = $("#verdict-reason");
const verdictNext = $("#verdict-next");
const verdictImmediate = $("#verdict-immediate");
const verdictFlags = $("#verdict-flags");
const reasonBlock = $("#reason-block");
const nextBlock = $("#next-block");
const helpBlock = $("#help-block");
const guarantee = $("#verdict-guarantee");
const familyLink = $("#family-link");
const familyNote = $("#family-note");
const familyStatus = $("#family-status");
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

  document.querySelectorAll("[data-i18n-aria]").forEach((element) => {
    const value = getPath(copy, element.dataset.i18nAria);
    if (typeof value === "string") {
      element.setAttribute("aria-label", value);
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

  // The confirm screen is shared by the photo and voice paths, so its heading
  // depends on how the text arrived.
  if (state.confirmOrigin === "voice") {
    confirmHeading.textContent = copy.speak.confirmHeading;
  }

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
      clipboardNote.hidden = true;
      updateExamples();
      messageInput.focus();
    });
    item.append(button);
    exampleList.append(item);
  });

  updateExamples();
}

// Four examples while the box is empty; one "Try an example" button once there
// is text to protect. Nothing is hidden behind a hover or a long press.
function updateExamples() {
  const hasText = messageInput.value.trim().length > 0;

  // With text in the box the examples step back, so they cannot cover the
  // message or push the Check button off the screen.
  exampleList.hidden = hasText;
  examplesTitle.hidden = hasText;
  examplesToggle.hidden = !hasText;
  clipboardButton.hidden = hasText;
}

function expandExamples() {
  exampleList.hidden = false;
  examplesTitle.hidden = false;
  examplesToggle.hidden = true;
  const first = exampleList.querySelector("button");
  if (first) {
    first.focus();
  }
}

// ----------------------------------------------------------------- screens

// The stack mirrors the browser's own history entries, one per screen. Back
// events are matched against it, so a screen is never guessed from the DOM.
let navStack = [ROOT];

// Set while a Back is in flight, so a double tap cannot go back two screens.
let leaving = false;

function recordScreen(name, replace) {
  navStack = replace ? replaceScreen(navStack, name) : pushScreen(navStack, name);
  const entry = { screen: name, index: navStack.length - 1 };
  if (replace) {
    window.history.replaceState(entry, "");
  } else {
    window.history.pushState(entry, "");
  }
}

// Move to a screen without touching history. Back itself uses this.
function paint(name, focus) {
  leaving = false;

  if (state.screen === "paste" && name !== "paste") {
    clipboardNote.hidden = true;
    clipboardNote.textContent = "";
  }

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

  if (name === "paste") {
    updateExamples();
  }

  if (!focus) {
    return;
  }
  if (name === "home") {
    homeHeading.tabIndex = -1;
    homeHeading.focus();
  } else if (name === "paste") {
    pasteHeading.tabIndex = -1;
    pasteHeading.focus();
  } else if (name === "confirm") {
    confirmHeading.tabIndex = -1;
    confirmHeading.focus();
  } else if (name === "problem") {
    problemHeading.tabIndex = -1;
    problemHeading.focus();
  } else if (name === "verdict") {
    verdictHeading.focus();
  } else if (name === "checking") {
    checkingStop.focus();
  } else if (name === "reading") {
    readingStop.focus();
  } else if (name === "speaking") {
    speakingHeading.tabIndex = -1;
    speakingHeading.focus();
  }
}

// `replace` is for the waiting screens: checking and reading are not places,
// so whatever follows them takes their history entry instead of adding one.
function show(name, { focus = true, replace = false } = {}) {
  const previous = state.screen;
  paint(name, focus);
  if (name !== previous) {
    recordScreen(name, replace);
  }
}

function goBack() {
  if (leaving) {
    return;
  }
  if (!canGoBack(navStack)) {
    paint(ROOT, true);
    return;
  }
  leaving = true;
  window.history.back();
}

function onPopState(event) {
  // A check, a photo read, or a microphone still running belongs to the
  // screen we are leaving. Stop it before anything else happens.
  cancelCheck();
  cancelPhotoRead();
  cancelVoice();

  const index =
    event.state && Number.isInteger(event.state.index) ? event.state.index : 0;
  navStack = stackAt(navStack, index);
  paint(navStack[navStack.length - 1], true);
}

function showError(message) {
  pasteError.textContent = message;
  pasteError.hidden = false;
}

function clearError() {
  pasteError.textContent = "";
  pasteError.hidden = true;
}

function showClipboardNote(message) {
  clipboardNote.textContent = message;
  clipboardNote.hidden = false;
}

async function pasteFromClipboard() {
  const copy = strings();

  if (!navigator.clipboard || typeof navigator.clipboard.readText !== "function") {
    showClipboardNote(copy.paste.clipboardFailed);
    messageInput.focus();
    return;
  }

  let text = "";
  try {
    text = await navigator.clipboard.readText();
  } catch {
    // Permission denied, or the page is not in a secure context. Say so and
    // put the cursor where the person can paste by hand.
    showClipboardNote(copy.paste.clipboardFailed);
    messageInput.focus();
    return;
  }

  const trimmed = String(text || "").trim();
  if (!trimmed) {
    showClipboardNote(copy.paste.clipboardEmpty);
    messageInput.focus();
    return;
  }

  messageInput.value = trimmed.slice(0, PASTE_MAX_CHARS);
  clearError();
  showClipboardNote(copy.paste.clipboardDone);
  updateExamples();
  messageInput.focus();
}

// ------------------------------------------------------------------- check

let slowTimer = 0;

// The check currently in flight, if any. A run is an object so that a
// cancelled run can be recognised even after a new one has started.
let checkRun = null;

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
function fetchOnce(text, run) {
  return async () => {
    const controller = new AbortController();
    run.abort = controller;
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
      if (run.abort === controller) {
        run.abort = null;
      }
    }
  };
}

function cancelCheck() {
  if (!checkRun) {
    return;
  }
  checkRun.cancelled = true;
  if (checkRun.abort) {
    checkRun.abort.abort();
  }
  checkRun = null;
  stopSlowNotice();
  state.checking = false;
}

async function runCheck(text, { replace = false } = {}) {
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
  show("checking", { replace });
  startSlowNotice();

  const run = { cancelled: false, abort: null };
  checkRun = run;

  let outcome = { status: 0, body: null };

  try {
    outcome = await checkMessage({
      fetchOnce: fetchOnce(trimmed, run),
      sleep,
      isCancelled: () => run.cancelled,
    });
  } finally {
    if (checkRun === run) {
      stopSlowNotice();
      state.checking = false;
      checkRun = null;
    }
  }

  // The person stopped waiting, or pressed Back. The screen has already moved
  // on, so a late answer must not drag them to a verdict they did not ask for.
  if (run.cancelled) {
    return;
  }

  state.result = normalizeResponse(outcome.status, outcome.body, state.language);
  renderResult();
  show("verdict", { replace: true });
  speakResult();
}

// ------------------------------------------------------------------- photo

// The photo read currently in flight, if any.
let photoRun = null;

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

async function uploadPhoto(blob, run) {
  const controller = new AbortController();
  run.abort = controller;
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
    if (run.abort === controller) {
      run.abort = null;
    }
  }
}

function cancelPhotoRead() {
  if (!photoRun) {
    return;
  }
  photoRun.cancelled = true;
  if (photoRun.abort) {
    photoRun.abort.abort();
  }
  photoRun = null;
  state.photoBusy = false;
  photoInput.value = "";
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
  // The reading screen was a wait; the problem takes its place in history.
  show("problem", { replace: true });
}

async function handlePhoto(file) {
  if (!file || state.photoBusy) {
    return;
  }

  const run = { cancelled: false, abort: null };
  photoRun = run;
  state.photoBusy = true;
  state.problem = null;
  // A retry from the problem screen takes its place, so Back does not walk
  // into the failure the person just moved past.
  show("reading", { replace: state.screen === "problem" });

  try {
    const blob = await downscale(file);
    if (run.cancelled) {
      return;
    }
    if (!blob) {
      showProblem({ kind: "error", code: "decode" });
      return;
    }

    const result = await uploadPhoto(blob, run);
    if (run.cancelled) {
      return;
    }
    if (result.kind === "error") {
      showProblem({ kind: "error", code: result.code });
      return;
    }

    const text = result.text.trim().slice(0, CONFIRM_MAX_CHARS);
    if (text.length < 10) {
      showProblem({ kind: "empty" });
      return;
    }

    state.confirmOrigin = "photo";
    confirmHeading.textContent = strings().photo.confirmHeading;
    confirmText.value = text;
    confirmError.textContent = "";
    confirmError.hidden = true;
    show("confirm", { replace: true });
  } catch {
    if (!run.cancelled) {
      showProblem({ kind: "error", code: "decode" });
    }
  } finally {
    if (photoRun === run) {
      state.photoBusy = false;
      photoInput.value = "";
      photoRun = null;
    }
  }
}

// ------------------------------------------------------------------- voice

// The recognition object currently listening, if any.
let voiceRun = null;

function voiceSupport() {
  return window.SpeechRecognition || window.webkitSpeechRecognition || null;
}

/**
 * Put the speaking screen into one state.
 *
 * The heading, the sentence and the single main button all change together, so
 * there is never a screen with nothing to do on it.
 */
function showSpeaking(mode) {
  state.voiceMode = mode;
  const copy = strings().speak;

  speechLive.textContent = "";
  speakingHint.hidden = true;
  speakingAction.hidden = false;

  if (mode === "listening") {
    speakingHeading.textContent = copy.heading;
    speakingStatus.textContent = copy.listening;
    speakingAction.textContent = copy.stop;
    if (state.language === "ta") {
      speakingHint.textContent = copy.tamilNote;
      speakingHint.hidden = false;
    }
    return;
  }

  const messages = {
    unsupported: [copy.cannotListen, copy.unsupported],
    denied: [copy.cannotHear, copy.denied],
    noLanguage: [copy.cannotHear, copy.noLanguage],
    noSpeech: [copy.cannotHear, copy.noSpeech],
    error: [copy.cannotHear, copy.unavailable],
  };
  const [heading, status] = messages[mode] || messages.error;

  speakingHeading.textContent = heading;
  speakingStatus.textContent = status;
  speakingAction.textContent =
    voiceActionFor(mode) === "paste" ? copy.paste : copy.retry;
}

function acceptSpeech(text) {
  const clean = text.trim().slice(0, CONFIRM_MAX_CHARS);
  state.message = clean;
  state.confirmOrigin = "voice";
  confirmHeading.textContent = strings().speak.confirmHeading;
  confirmText.value = clean;
  confirmError.textContent = "";
  confirmError.hidden = true;
  // The listening screen was a wait; the confirm screen takes its place.
  show("confirm", { replace: true });
}

function cancelVoice() {
  if (!voiceRun) {
    return;
  }
  const run = voiceRun;
  voiceRun = null;
  run.cancelled = true;
  if (run.recognition) {
    try {
      run.recognition.abort();
    } catch {
      // Already stopped.
    }
  }
}

function stopVoice() {
  if (voiceRun && voiceRun.recognition) {
    try {
      // stop() keeps whatever was already heard; abort() would throw it away.
      voiceRun.recognition.stop();
    } catch {
      // Nothing to stop.
    }
  }
}

function startVoice() {
  if (voiceRun) {
    return;
  }

  const Recognition = voiceSupport();
  if (!Recognition) {
    show("speaking", { replace: state.screen === "speaking" });
    showSpeaking("unsupported");
    return;
  }

  const run = { cancelled: false, recognition: null, heard: "", final: "", failed: false };
  voiceRun = run;
  show("speaking", { replace: state.screen === "speaking" });
  showSpeaking("listening");

  let recognition;
  try {
    recognition = new Recognition();
  } catch {
    voiceRun = null;
    showSpeaking("error");
    return;
  }

  run.recognition = recognition;
  recognition.lang = voiceLanguage(state.language);
  recognition.interimResults = true;
  recognition.continuous = false;
  recognition.maxAlternatives = 1;

  recognition.onresult = (event) => {
    let interim = "";
    for (let index = event.resultIndex; index < event.results.length; index += 1) {
      const result = event.results[index];
      const text = result[0] ? result[0].transcript : "";
      if (result.isFinal) {
        run.final += text;
      } else {
        interim += text;
      }
    }
    run.heard = (run.final + interim).trim();
    speechLive.textContent = run.heard;
  };

  recognition.onerror = (event) => {
    run.failed = true;
    if (run.cancelled) {
      return;
    }
    voiceRun = null;
    showSpeaking(voiceModeForError(event.error));
  };

  recognition.onend = () => {
    if (run.cancelled || run.failed || voiceRun !== run) {
      return;
    }
    // Use a final result if there is one, otherwise the last interim words:
    // losing what the person said is worse than showing an imperfect guess,
    // and they confirm it before anything is checked.
    const text = (run.final || run.heard).trim();
    voiceRun = null;
    if (text) {
      acceptSpeech(text);
    } else {
      showSpeaking("noSpeech");
    }
  };

  try {
    recognition.start();
  } catch {
    voiceRun = null;
    showSpeaking("error");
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
  const isDontTrust = !isFailSafe && key === "dont_trust";
  const flags =
    !isFailSafe &&
    (isDontTrust || key === "be_careful") &&
    Array.isArray(result.red_flags)
      ? result.red_flags
      : [];

  verdictCard.dataset.verdict = key;
  icons.forEach((icon) => {
    icon.classList.toggle("is-active", icon.dataset.icon === key);
  });

  verdictFlags.replaceChildren();
  flags.forEach((flag) => {
    const item = document.createElement("li");
    item.textContent = flag;
    verdictFlags.append(item);
  });

  if (isFailSafe) {
    verdictHeading.textContent = result.message;
    verdictImmediate.textContent = "";
    verdictImmediate.hidden = true;
    verdictReason.textContent = "";
    verdictNext.textContent = "";
    reasonBlock.hidden = true;
    nextBlock.hidden = true;
    helpBlock.hidden = true;
    guarantee.hidden = true;
    familyLink.hidden = true;
    familyNote.hidden = true;
    familyStatus.hidden = true;
    familyStatus.textContent = "";
  } else {
    verdictHeading.textContent = copy.verdict.labels[key];

    // The big instruction is only ever a real one from the answer, and only
    // on the verdict that needs it.
    const action = isDontTrust ? result.immediate_action : null;
    verdictImmediate.textContent = action || "";
    verdictImmediate.hidden = !action;

    // A list when there is one, the single sentence when there is not. The
    // "Why" block is never blank.
    verdictReason.textContent = result.reason;
    verdictReason.hidden = flags.length > 0;
    verdictFlags.hidden = flags.length === 0;

    verdictNext.textContent = result.next_step;
    reasonBlock.hidden = false;
    nextBlock.hidden = false;
    helpBlock.hidden = !isDontTrust;
    guarantee.hidden = key !== "looks_fine";

    familyLink.hidden = !isDontTrust;
    familyNote.hidden = !isDontTrust;
    familyStatus.hidden = true;
    familyStatus.textContent = "";
    if (isDontTrust) {
      familyLink.href = familyUrl(state.message, result.language);
    }
  }

  // There is always a way off this screen, including on the highest-risk
  // verdict where the family message is the main action.
  checkAnother.hidden = false;
  checkAnother.classList.toggle("btn-primary", !isDontTrust);
  checkAnother.classList.toggle("btn-secondary", isDontTrust);
  replayButton.hidden = false;
  voiceNotice.hidden = true;
}

function familyMessage(text, language) {
  const copy = STRINGS[language] || STRINGS.en;
  const short =
    text.length > FAMILY_MAX_CHARS
      ? `${text.slice(0, FAMILY_MAX_CHARS - 3)}...`
      : text;
  return copy.familyMessage.replace("{text}", short);
}

function familyUrl(text, language) {
  return `https://wa.me/?text=${encodeURIComponent(familyMessage(text, language))}`;
}

function showFamilyStatus(message) {
  familyStatus.textContent = message;
  familyStatus.hidden = false;
}

function openFamily(event) {
  // Leave modified clicks to the browser, so "open in a new tab" still works.
  if (
    event.metaKey ||
    event.ctrlKey ||
    event.shiftKey ||
    event.altKey ||
    event.button !== 0
  ) {
    return;
  }

  event.preventDefault();

  // A fresh try replaces whatever the last one said.
  familyStatus.hidden = true;
  familyStatus.textContent = "";

  let opened = null;
  try {
    // No "noopener" feature string here: with it, the browser returns null
    // even on success, and a blocked popup could not be told from an open one.
    opened = window.open(familyLink.href, "_blank");
  } catch {
    opened = null;
  }

  if (opened) {
    try {
      opened.opener = null;
    } catch {
      // Cross-origin windows cannot be touched, which is the safe outcome.
    }
    return;
  }

  shareFamily();
}

async function shareFamily() {
  const copy = strings();
  const message = familyMessage(
    state.message,
    state.result ? state.result.language : state.language,
  );

  if (navigator.share) {
    try {
      await navigator.share({ text: message });
      return;
    } catch (error) {
      if (error && error.name === "AbortError") {
        return;
      }
    }
  }

  try {
    if (!navigator.clipboard || typeof navigator.clipboard.writeText !== "function") {
      throw new Error("unavailable");
    }
    await navigator.clipboard.writeText(message);
    showFamilyStatus(copy.verdict.familyCopied);
  } catch {
    showFamilyStatus(copy.verdict.familyFailed);
  }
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

  let text = result.message;
  if (result.kind !== "failsafe") {
    const parts = [copy.verdict.labels[result.verdict]];
    if (result.verdict === "dont_trust" && result.immediate_action) {
      parts.push(result.immediate_action);
    }
    if (Array.isArray(result.red_flags) && result.red_flags.length) {
      parts.push(...result.red_flags);
    } else {
      parts.push(result.reason);
    }
    parts.push(result.next_step);
    text = `${parts.filter(Boolean).join(". ")}.`;
  }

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

  // A microphone already running would keep listening in the old language.
  if (state.screen === "speaking") {
    const listening = state.voiceMode === "listening";
    cancelVoice();
    showSpeaking(state.voiceMode || "listening");
    if (listening) {
      startVoice();
    }
    return;
  }

  // The verdict is language-specific, so ask again with the same text.
  if (state.screen === "verdict" && state.message) {
    runCheck(state.message, { replace: true });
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

  $("#go-speak").addEventListener("click", startVoice);

  speakingAction.addEventListener("click", () => {
    const action = voiceActionFor(state.voiceMode);
    if (action === "stop") {
      stopVoice();
    } else if (action === "paste") {
      cancelVoice();
      show("paste", { replace: true });
    } else {
      cancelVoice();
      startVoice();
    }
  });

  speakingBack.addEventListener("click", () => {
    cancelVoice();
    goBack();
  });

  photoInput.addEventListener("change", () => {
    handlePhoto(photoInput.files && photoInput.files[0]);
  });

  $("#paste-back").addEventListener("click", goBack);

  pasteForm.addEventListener("submit", (event) => {
    event.preventDefault();
    runCheck(messageInput.value);
  });

  messageInput.addEventListener("input", () => {
    clearError();
    clipboardNote.hidden = true;
    updateExamples();
  });

  examplesToggle.addEventListener("click", expandExamples);
  clipboardButton.addEventListener("click", pasteFromClipboard);
  familyLink.addEventListener("click", openFamily);

  confirmForm.addEventListener("submit", (event) => {
    event.preventDefault();
    runCheck(confirmText.value);
  });

  confirmText.addEventListener("input", () => {
    confirmError.textContent = "";
    confirmError.hidden = true;
  });

  $("#confirm-back").addEventListener("click", goBack);

  problemBack.addEventListener("click", goBack);

  checkingStop.addEventListener("click", () => {
    cancelCheck();
    goBack();
  });

  readingStop.addEventListener("click", () => {
    cancelPhotoRead();
    goBack();
  });

  $("#photo-retry").addEventListener("click", () => photoInput.click());

  $("#photo-to-paste").addEventListener("click", () => show("paste"));

  checkAnother.addEventListener("click", () => {
    // The last verdict stays in memory, so Back from the paste screen shows
    // the same answer rather than an empty one.
    messageInput.value = "";
    clearError();
    clipboardNote.hidden = true;
    clipboardNote.textContent = "";
    show("paste");
  });

  replayButton.addEventListener("click", speakResult);

  window.addEventListener("popstate", onPopState);
  window.addEventListener("pagehide", () => {
    cancelVoice();
    stopSpeech();
  });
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

  // The home screen is the first history entry. Every screen after it pushes
  // an entry, so the phone's Back button has somewhere to go.
  window.history.replaceState({ screen: ROOT, index: 0 }, "");

  show("home", { focus: false });
  warmUp();
  registerServiceWorker();
}

init();

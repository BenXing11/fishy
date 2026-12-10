// Fishy? front end. One screen at a time, no framework, no build step.
//
// The message text lives in memory only: never in localStorage, never in the
// URL, never in a log.

import { stringsFor } from "./i18n.js";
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
const PHOTO_MAX_SIDE = 1600;
const PHOTO_QUALITY = 0.85;

const STORAGE_LANGUAGE = "fishy.language";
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
const verdictHeading = $("#verdict-heading");
const verdictCard = $("#verdict-card");
const verdictReason = $("#verdict-reason");
const verdictNext = $("#verdict-next");
const reasonBlock = $("#reason-block");
const nextBlock = $("#next-block");
const guarantee = $("#verdict-guarantee");
const familyLink = $("#family-link");
const checkAnother = $("#check-another");
const verdictBack = $("#verdict-back");
const replayButton = $("#replay");
const reloadButton = $("#reload");
const listenGroup = $("#listen-group");
const reasonHead = $("#reason-head");
const nextHead = $("#next-head");
const verdictHead = $(".verdict-head");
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
  return stringsFor(state.language);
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

  // The read-aloud controls live on the answer, so they leave with the verdict.
  listenGroup.hidden = name !== "verdict" || !voiceNotice.hidden;

  if (name === "home") {
    // Coming back to the start is a fresh start: neither message field keeps
    // the last text, whether Back came from the phone or the screen.
    messageInput.value = "";
    confirmText.value = "";
    clearError();
    confirmError.textContent = "";
    confirmError.hidden = true;
  }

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

// The answer's own way out: the person is done with that message, whether it
// came from a typed message, a photo or speech, so it goes back to the start
// rather than to the screen that fed it. One history jump, so the phone's Back
// from home still leaves the app instead of landing on a half-used screen.
function goHome() {
  if (leaving) {
    return;
  }
  if (navStack.length <= 1) {
    paint(ROOT, true);
    return;
  }
  leaving = true;
  window.history.go(-(navStack.length - 1));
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
  const copy = stringsFor(result.language);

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
    // On looks_fine the reason can only repeat the heading, so it is left out
    // rather than said twice. The guarantee line below carries the caution.
    reasonBlock.hidden = key === "looks_fine";
    nextBlock.hidden = false;
    guarantee.hidden = key !== "looks_fine";

    const isDontTrust = key === "dont_trust";
    familyLink.hidden = !isDontTrust;
    if (isDontTrust) {
      familyLink.href = familyUrl(state.message, result.language);
    }
  }

  // There is always a way off this screen, including on the highest-risk
  // verdict where the family message is the main action.
  checkAnother.hidden = false;
  const familyIsMain = key === "dont_trust";
  checkAnother.classList.toggle("btn-primary", !familyIsMain);
  checkAnother.classList.toggle("btn-secondary", familyIsMain);
  // Two buttons are enough on the screen where "Tell my family" is the main
  // offer; everywhere else the answer also offers the way back to the start.
  verdictBack.hidden = familyIsMain;

  // The read-aloud controls sit on the first heading of the answer: the reason
  // where there is one, the next step on looks_fine, and the band on the
  // fail-safe, which has no blocks at all. They are the same pair every time.
  const listenHost = isFailSafe
    ? verdictHead
    : key === "looks_fine"
      ? nextHead
      : reasonHead;
  listenHost.append(listenGroup);
  listenGroup.hidden = false;

  // A new answer starts at its top, whatever the last one was scrolled to.
  verdictCard.scrollTop = 0;

  voiceNotice.hidden = true;
}

function familyUrl(text, language) {
  const copy = stringsFor(language);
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

// Speak what is on the screen: the verdict word, the explanation when one is
// shown, the next step, and the caution line when it is shown. Saying a line
// that is hidden on screen would only repeat the verdict back at the person.
function spokenAnswer(copy, result) {
  const parts = [copy.verdict.labels[result.verdict]];
  if (!reasonBlock.hidden) {
    parts.push(result.reason);
  }
  parts.push(result.next_step);
  if (!guarantee.hidden) {
    parts.push(copy.verdict.guarantee);
  }

  // Each part is its own sentence; the stops are added here so a model-written
  // reason that arrives without one still sounds right out loud.
  return `${parts.map((part) => part.replace(/\.+$/, "")).join(". ")}.`;
}

// Bumped whenever the reading stops or is replaced, so a start that is still
// waiting for the voice list cannot begin talking after the person stopped it.
let speechRun = 0;

// The speaker is plain while the answer is being read, and carries one slash
// once it has stopped. The same function paints both states. aria-disabled,
// not disabled, so pressing Stop does not throw the keyboard focus away.
function setReading(reading) {
  replayButton.classList.toggle("is-stopped", !reading);
  replayButton.setAttribute("aria-disabled", String(!reading));
}

async function speakResult() {
  const result = state.result;
  if (!result) {
    return;
  }

  if (!("speechSynthesis" in window)) {
    setReading(false);
    showVoiceNotice(result.language);
    return;
  }

  const run = ++speechRun;
  setReading(true);

  const langTag = result.language === "ta" ? "ta-IN" : "en-IN";
  const copy = stringsFor(result.language);
  const text =
    result.kind === "failsafe"
      ? result.message
      : spokenAnswer(copy, result);

  const voices = await loadVoices();
  if (run !== speechRun) {
    return;
  }
  const voice = pickVoice(voices, langTag);

  if (!voice) {
    setReading(false);
    showVoiceNotice(result.language);
    return;
  }

  hideVoiceNotice();
  window.speechSynthesis.cancel();

  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = langTag;
  utterance.voice = voice;
  utterance.rate = 0.95;
  // A finished answer is a stopped answer: the speaker is slashed and the
  // reload control is the way to hear it again.
  utterance.onend = () => {
    if (run === speechRun) {
      setReading(false);
    }
  };
  utterance.onerror = () => {
    if (run === speechRun) {
      setReading(false);
    }
  };
  window.speechSynthesis.speak(utterance);
}

function showVoiceNotice(language) {
  const copy = stringsFor(language);
  voiceNotice.textContent = copy.verdict.voiceUnavailable;
  voiceNotice.hidden = false;
  listenGroup.hidden = true;
}

function hideVoiceNotice() {
  voiceNotice.hidden = true;
}

function stopSpeech() {
  speechRun += 1;
  if ("speechSynthesis" in window) {
    window.speechSynthesis.cancel();
  }
  setReading(false);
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

function wireEvents() {
  document.querySelectorAll("[data-lang]").forEach((button) => {
    button.addEventListener("click", () => setLanguage(button.dataset.lang));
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

  messageInput.addEventListener("input", clearError);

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
    show("paste");
  });

  verdictBack.addEventListener("click", goHome);

  replayButton.addEventListener("click", () => {
    // Nothing to stop once it has stopped; the reload control is the way on.
    if (replayButton.getAttribute("aria-disabled") === "true") {
      return;
    }
    stopSpeech();
  });
  reloadButton.addEventListener("click", speakResult);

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

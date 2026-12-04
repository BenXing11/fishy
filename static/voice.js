// Speech input helpers, kept pure so they can be tested without a microphone.
//
// The browser's SpeechRecognition is the one part of this app that cannot be
// exercised in a test: it needs a real person, a real microphone, and a
// permission prompt. Everything that decides what to say about a failure lives
// here instead.

/** The language tag to listen in. */
export function voiceLanguage(language) {
  return language === "ta" ? "ta-IN" : "en-IN";
}

/**
 * What to tell the person about a recognition error.
 *
 * `not-allowed` and `service-not-allowed` mean the microphone was refused, so
 * retrying is pointless until the browser setting changes. `no-speech` is the
 * ordinary "you were quiet" case. `language-not-supported` is the one Tamil
 * runs into on phones without a Tamil recogniser.
 */
export function voiceModeForError(code) {
  if (code === "not-allowed" || code === "service-not-allowed") {
    return "denied";
  }
  if (code === "no-speech") {
    return "noSpeech";
  }
  if (code === "language-not-supported") {
    return "noLanguage";
  }
  return "error";
}

/** What the single main button should do in a given state. */
export function voiceActionFor(mode) {
  if (mode === "listening") {
    return "stop";
  }
  if (mode === "unsupported" || mode === "noLanguage") {
    return "paste";
  }
  return "retry";
}

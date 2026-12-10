// All user-facing copy lives here. Nothing else in the app invents text.
//
// English is the maintained copy. Tamil is FROZEN: it ships as-is, it is NOT
// native-reviewed, and it is not retranslated as part of normal work. Do not
// edit the ta block without a native speaker.
//
// New copy ships in English only, marked with a TODO. A key that is missing or
// blank in ta resolves to English in stringsFor(), so Tamil never goes blank.
// Keep strings short: they are read aloud to older adults.

export const STRINGS = {
  en: {
    tagline: "Wait, Check First",
    skipToContent: "Skip to content",
    languageLabel: "Language",
    home: {
      paste: "Paste a message",
      photo: "Photo",
      speak: "Speak",
    },
    paste: {
      heading: "Paste the message",
      label: "The message you received",
      privacy:
        "Your message is sent to an online AI service to be checked. We do not store it.",
      check: "Check this",
      back: "Back",
      examplesTitle: "Try an example",
      empty: "Please paste the message first.",
      exampleLabels: [
        "Digital arrest",
        "KYC link",
        "Bank debit",
        "OTP for a payment",
      ],
      examples: [
        "This is CBI. A parcel in your name has drugs. You are under digital arrest. Stay on this video call and do not tell anyone. Transfer Rs 50,000 to verify your account.",
        "Dear customer, your bank KYC has expired. Your account will be blocked today. Update now: http://bank-kyc-update.xyz/login",
        "Rs 1,200.00 debited from your account ending 4321 on 04-Dec at a grocery store. If this was not you, call the number on your card.",
        "123456 is your OTP for the payment of Rs 850 at an online store. Do not share it with anyone.",
      ],
    },
    photo: {
      reading: "Reading your photo...",
      confirmHeading: "Here is what I read from your photo",
      problemHeading: "I couldn't read this photo",
      confirmHint: "Please fix anything that looks wrong, then check it",
      check: "Check this",
      back: "Back",
      stopReading: "Stop reading",
      tryAnother: "Try another photo",
      pasteInstead: "Paste the message",
      emptyRead:
        "I couldn't read much from this photo. Try a clearer photo, or type the message.",
      // Shown under every photo failure. The app never guesses a verdict from
      // an image it could not read.
      failureNote: "Don't act on the message yet.",
      errors: {
        decode: "I couldn't open that photo. Please take another one.",
        not_an_image: "That file is not a photo I can read. Please choose a photo.",
        too_large: "That photo is too big for me to read. Please take a new one.",
        busy: "I am still reading another photo. Please try again in a moment.",
        unreadable:
          "I couldn't read this photo. Please try again, or paste the text instead.",
        timeout: "Reading this photo took too long. Please try again.",
        unavailable:
          "I can't read photos right now. Please paste the text instead.",
        network:
          "I couldn't reach the service. Please check your connection and try again.",
      },
    },
    speak: {
      heading: "Listening",
      listening: "Speak now. Your words will appear here.",
      stop: "Stop listening",
      back: "Back",
      confirmHeading: "Here is what I heard",
      cannotListen: "This phone cannot listen",
      unsupported:
        "This phone's browser cannot listen. You can paste the message or use a photo instead.",
      cannotHear: "I couldn't hear you",
      denied:
        "I need permission to use the microphone. Allow the microphone in your browser settings, then try again.",
      noSpeech: "I didn't hear anything. Please try again.",
      noLanguage:
        "Tamil listening is not available on this phone. Please type the message instead.",
      unavailable: "I couldn't hear you. Please try again.",
      retry: "Try again",
      paste: "Paste the message",
      tamilNote:
        "Tamil listening is not available on every phone. If the words look wrong, type the message instead.",
    },
    checking: "Checking this message...",
    checkingSlow:
      "Still checking. This can take up to a minute the first time.",
    checkingStop: "Stop waiting",
    verdict: {
      why: "Explanation",
      next: "What to do next",
      labels: {
        dont_trust: "Don't trust this",
        be_careful: "Be careful",
        looks_fine: "No warning signs found",
        not_sure: "Not sure - ask someone you trust",
      },
      guarantee:
        "This is not a guarantee. If anything feels wrong, ask someone you trust.",
      replay: "Read it again",
      tellFamily: "Tell my family",
      checkAnother: "Check another message",
      back: "Back",
      voiceUnavailable:
        "Voice is not available on this device. Please read the answer above.",
      failSafe: "I couldn't check this. Don't act on it yet.",
    },
    familyMessage:
      'I got this message and the app says do not trust it. Here is the message: "{text}" Please help me check it.',
  },

  // FROZEN - shipped as-is and not native-reviewed. Do not edit or retranslate.
  // New keys go in en only; they resolve here through the English fallback.
  ta: {
    tagline: "முதலில் சரிபாருங்கள்",
    skipToContent: "உள்ளடக்கத்திற்குச் செல்லவும்",
    languageLabel: "மொழி",
    home: {
      paste: "செய்தியை ஒட்டவும்",
      photo: "புகைப்படம்",
      speak: "பேசுங்கள்",
    },
    paste: {
      heading: "செய்தியை ஒட்டுங்கள்",
      label: "நீங்கள் பெற்ற செய்தி",
      privacy:
        "உங்கள் செய்தி சரிபார்க்கப்பட ஒரு இணைய AI சேவைக்கு அனுப்பப்படும். நாங்கள் அதைச் சேமிக்க மாட்டோம்.",
      check: "இதைச் சரிபார்க்கவும்",
      back: "பின்செல்",
      examplesTitle: "ஒரு உதாரணத்தை முயற்சிக்கவும்",
      empty: "முதலில் செய்தியை ஒட்டவும்.",
      exampleLabels: [
        "டிஜிட்டல் கைது",
        "KYC இணைப்பு",
        "வங்கிப் பற்று",
        "பணம் செலுத்தும் OTP",
      ],
      examples: [
        "இது சிபிஐ. உங்கள் பெயரில் உள்ள பார்சலில் போதைப்பொருள் உள்ளது. நீங்கள் டிஜிட்டல் கைதில் உள்ளீர்கள். இந்த வீடியோ காலில் இருங்கள், யாரிடமும் சொல்ல வேண்டாம். உங்கள் கணக்கைச் சரிபார்க்க ரூ.50,000 அனுப்பவும்.",
        "அன்புள்ள வாடிக்கையாளரே, உங்கள் வங்கி KYC காலாவதியானது. இன்று உங்கள் கணக்கு முடக்கப்படும். இப்போது புதுப்பிக்கவும்: http://bank-kyc-update.xyz/login",
        "உங்கள் கணக்கு 4321-ல் இருந்து டிசம்பர் 04 அன்று மளிகைக் கடையில் ரூ.1,200.00 பற்றப்பட்டது. இது நீங்கள் செய்தது இல்லை என்றால், உங்கள் கார்டில் உள்ள எண்ணில் அழைக்கவும்.",
        "ஆன்லைன் கடையில் ரூ.850 பணம் செலுத்துவதற்கான உங்கள் OTP 123456. இதை யாருக்கும் பகிர வேண்டாம்.",
      ],
    },
    // NEEDS NATIVE REVIEW - Slice 5 (photo path). Every Tamil string added in
    // this slice is in this one block. Do not ship before a native speaker has
    // read it.
    photo: {
      reading: "உங்கள் புகைப்படத்தைப் படிக்கிறேன்...",
      confirmHeading: "உங்கள் புகைப்படத்தில் நான் படித்தது இதுதான்",
      problemHeading: "இந்தப் புகைப்படத்தை என்னால் படிக்க முடியவில்லை",
      confirmHint: "தவறாகத் தெரிவதைத் திருத்தி, பிறகு சரிபார்க்கவும்",
      check: "இதைச் சரிபார்க்கவும்",
      back: "பின்செல்",
      // NEEDS NATIVE REVIEW - Slice 7 (getting unstuck).
      stopReading: "படிப்பதை நிறுத்து",
      tryAnother: "வேறு புகைப்படம் முயற்சிக்கவும்",
      pasteInstead: "செய்தியை ஒட்டவும்",
      emptyRead:
        "இந்தப் புகைப்படத்தில் இருந்து அதிகம் படிக்க முடியவில்லை. தெளிவான புகைப்படத்தை முயற்சிக்கவும், அல்லது செய்தியைத் தட்டச்சு செய்யவும்.",
      failureNote: "அந்தச் செய்தியின் மேல் இப்போது எதுவும் செய்ய வேண்டாம்.",
      errors: {
        decode:
          "அந்தப் புகைப்படத்தை என்னால் திறக்க முடியவில்லை. வேறு புகைப்படம் எடுக்கவும்.",
        not_an_image:
          "அந்தக் கோப்பு என்னால் படிக்கக்கூடிய புகைப்படம் அல்ல. ஒரு புகைப்படத்தைத் தேர்ந்தெடுக்கவும்.",
        too_large:
          "அந்தப் புகைப்படம் என்னால் படிக்க முடியாத அளவுக்குப் பெரியது. புதிய புகைப்படம் எடுக்கவும்.",
        busy: "இன்னொரு புகைப்படத்தை இப்போது படித்துக் கொண்டிருக்கிறேன். சிறிது நேரம் கழித்து மீண்டும் முயற்சிக்கவும்.",
        unreadable:
          "இந்தப் புகைப்படத்தை என்னால் படிக்க முடியவில்லை. மீண்டும் முயற்சிக்கவும், அல்லது செய்தியை ஒட்டவும்.",
        timeout:
          "இந்தப் புகைப்படத்தைப் படிக்க அதிக நேரம் ஆனது. மீண்டும் முயற்சிக்கவும்.",
        unavailable:
          "இப்போது என்னால் புகைப்படங்களைப் படிக்க முடியவில்லை. செய்தியை ஒட்டவும்.",
        network:
          "சேவையை அணுக முடியவில்லை. இணைய இணைப்பைச் சரிபார்த்து மீண்டும் முயற்சிக்கவும்.",
      },
    },
    // NEEDS NATIVE REVIEW - Slice 8 (voice input). Every string here is a
    // draft translation. Do not ship before a native speaker has read it.
    speak: {
      heading: "கேட்கிறேன்",
      listening: "இப்போது பேசுங்கள். உங்கள் வார்த்தைகள் இங்கே தோன்றும்.",
      stop: "கேட்பதை நிறுத்து",
      back: "பின்செல்",
      confirmHeading: "நான் கேட்டது இதுதான்",
      cannotListen: "இந்தத் தொலைபேசியால் கேட்க முடியாது",
      unsupported:
        "இந்தத் தொலைபேசியின் உலாவியால் கேட்க முடியாது. செய்தியை ஒட்டவும் அல்லது புகைப்படம் பயன்படுத்தவும்.",
      cannotHear: "உங்களைக் கேட்க முடியவில்லை",
      denied:
        "ஒலிவாங்கியைப் பயன்படுத்த அனுமதி தேவை. உலாவி அமைப்புகளில் ஒலிவாங்கிக்கு அனுமதி கொடுத்து, மீண்டும் முயற்சிக்கவும்.",
      noSpeech: "எதுவும் கேட்கவில்லை. மீண்டும் முயற்சிக்கவும்.",
      noLanguage:
        "இந்தத் தொலைபேசியில் தமிழ் கேட்பது இல்லை. செய்தியைத் தட்டச்சு செய்யவும்.",
      unavailable: "உங்களைக் கேட்க முடியவில்லை. மீண்டும் முயற்சிக்கவும்.",
      retry: "மீண்டும் முயற்சிக்கவும்",
      paste: "செய்தியை ஒட்டவும்",
      tamilNote:
        "எல்லா தொலைபேசிகளிலும் தமிழ் கேட்பது இல்லை. வார்த்தைகள் தவறாகத் தெரிந்தால், செய்தியைத் தட்டச்சு செய்யவும்.",
    },
    checking: "இந்தச் செய்தியைச் சரிபார்க்கிறோம்...",
    // NEEDS NATIVE REVIEW - Slice 6 (cold start).
    checkingSlow:
      "இன்னும் சரிபார்க்கிறேன். முதல் முறை ஒரு நிமிடம் வரை ஆகலாம்.",
    // NEEDS NATIVE REVIEW - Slice 7 (getting unstuck).
    checkingStop: "காத்திருப்பதை நிறுத்து",
    verdict: {
      why: "விளக்கம்",
      next: "அடுத்து என்ன செய்ய வேண்டும்",
      labels: {
        dont_trust: "இதை நம்ப வேண்டாம்",
        be_careful: "கவனமாக இருங்கள்",
        looks_fine: "எச்சரிக்கை அறிகுறிகள் எதுவும் கிடைக்கவில்லை",
        not_sure: "உறுதியாகத் தெரியவில்லை - நம்பிக்கையான ஒருவரிடம் கேளுங்கள்",
      },
      guarantee:
        "இது உத்தரவாதம் அல்ல. ஏதாவது சரியில்லை என்று தோன்றினால், நம்பிக்கையான ஒருவரிடம் கேளுங்கள்.",
      replay: "மீண்டும் படிக்கவும்",
      tellFamily: "என் குடும்பத்திற்குச் சொல்லுங்கள்",
      checkAnother: "வேறொரு செய்தியைச் சரிபார்க்கவும்",
      back: "பின்செல்",
      voiceUnavailable:
        "இந்தச் சாதனத்தில் குரல் வசதி இல்லை. மேலே உள்ள பதிலைப் படிக்கவும்.",
      failSafe: "இதை என்னால் சரிபார்க்க முடியவில்லை. இப்போது எதுவும் செய்ய வேண்டாம்.",
    },
    familyMessage:
      'இந்தச் செய்தி எனக்கு வந்தது. இதை நம்ப வேண்டாம் என்று செயலி சொல்கிறது. செய்தி: "{text}" தயவுசெய்து இதைச் சரிபார்க்க உதவுங்கள்.',
  },
};

function isPlainObject(value) {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

// A key that is missing or blank in the selected language resolves to English.
// A missing key must never reach the screen as undefined, and never leave an
// empty line. Arrays (the paste examples) are taken whole, never merged.
function withFallback(base, overrides) {
  if (!isPlainObject(overrides)) {
    return base;
  }

  const merged = { ...base };
  for (const [key, value] of Object.entries(overrides)) {
    if (isPlainObject(value)) {
      merged[key] = withFallback(isPlainObject(base[key]) ? base[key] : {}, value);
    } else if (typeof value === "string" && value.trim() === "") {
      continue;
    } else if (value !== undefined && value !== null) {
      merged[key] = value;
    }
  }
  return merged;
}

export function stringsFor(language) {
  const selected = STRINGS[language];
  if (!selected || language === "en") {
    return STRINGS.en;
  }
  return withFallback(STRINGS.en, selected);
}

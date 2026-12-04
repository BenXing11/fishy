// All user-facing copy lives here. Nothing else in the app invents text.
//
// The Tamil block is a first draft and NEEDS NATIVE REVIEW before launch.
// Keep strings short: they are read aloud to older adults.

export const STRINGS = {
  en: {
    tagline: "Wait, Check First",
    skipToContent: "Skip to content",
    languageLabel: "Language",
    textSizeLabel: "Text size",
    textSize: {
      normal: "Normal text size",
      large: "Large text size",
      xlarge: "Extra large text size",
    },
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
    checking: "Checking this message...",
    verdict: {
      why: "Why",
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
      voiceUnavailable:
        "Voice is not available on this device. Please read the answer above.",
      failSafe: "I couldn't check this. Don't act on it yet.",
    },
    familyMessage:
      'I got this message and the app says do not trust it. Here is the message: "{text}" Please help me check it.',
  },

  // NEEDS NATIVE REVIEW - every string below is a draft translation.
  ta: {
    tagline: "முதலில் சரிபாருங்கள்",
    skipToContent: "உள்ளடக்கத்திற்குச் செல்லவும்",
    languageLabel: "மொழி",
    textSizeLabel: "எழுத்து அளவு",
    textSize: {
      normal: "சாதாரண எழுத்து அளவு",
      large: "பெரிய எழுத்து அளவு",
      xlarge: "மிகப் பெரிய எழுத்து அளவு",
    },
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
    checking: "இந்தச் செய்தியைச் சரிபார்க்கிறோம்...",
    verdict: {
      why: "ஏன்",
      next: "அடுத்து என்ன செய்ய வேண்டும்",
      labels: {
        dont_trust: "இதை நம்ப வேண்டாம்",
        be_careful: "கவனமாக இருங்கள்",
        looks_fine: "எச்சரிக்கை அறிகுறிகள் எதுவும் இல்லை",
        not_sure: "உறுதியாகத் தெரியவில்லை - நம்பிக்கையான ஒருவரிடம் கேளுங்கள்",
      },
      guarantee:
        "இது உத்தரவாதம் அல்ல. ஏதாவது சரியில்லை என்று தோன்றினால், நம்பிக்கையான ஒருவரிடம் கேளுங்கள்.",
      replay: "மீண்டும் படிக்கவும்",
      tellFamily: "என் குடும்பத்திற்குச் சொல்லுங்கள்",
      checkAnother: "வேறொரு செய்தியைச் சரிபார்க்கவும்",
      voiceUnavailable:
        "இந்தச் சாதனத்தில் குரல் வசதி இல்லை. மேலே உள்ள பதிலைப் படிக்கவும்.",
      failSafe: "இதை என்னால் சரிபார்க்க முடியவில்லை. இப்போது எதுவும் செய்ய வேண்டாம்.",
    },
    familyMessage:
      'இந்தச் செய்தி எனக்கு வந்தது. இதை நம்ப வேண்டாம் என்று செயலி சொல்கிறது. செய்தி: "{text}" தயவுசெய்து இதைச் சரிபார்க்க உதவுங்கள்.',
  },
};

export function stringsFor(language) {
  return STRINGS[language] || STRINGS.en;
}

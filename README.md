# Fishy?

**Wait, Check First.**

A scam checker for older people in India. You paste a message, take a photo of
it, or say what happened, and you get one calm answer in English or தமிழ்:
should I trust this, why, and what do I do next.

Demo: <https://fishy-lwi1.onrender.com> — a free instance that sleeps when idle,
so the first load can take a minute.

Video: <https://youtu.be/e2I4t2oM-0E> — 1:52, the whole path from a suspicious
message to a verdict, in English and Tamil.

## What it does

- Three big buttons: Paste, Photo, Speak.
- A photo is read with OCR. Speech is shown back as a transcript, and you
  confirm it before anything is checked.
- The answer is one verdict card: **Don't trust**, **Be careful**, or
  **Looks fine**. Word, icon and colour together, one reason, one next step.
- The verdict is read aloud, with one button to read it again and one to stop.
- On "Don't trust", "Tell my family" opens a prefilled WhatsApp message. It
  never contains a phone number.
- English and தமிழ்.
- Installs as a web app and has an offline page.

## Privacy

This is the part to read carefully.

- No accounts, no database, no history. The app does not keep your message.
- The app does not log your message. Its logs carry model names, error codes
  and timings, never text.
- Your message is sent to a third-party model provider to be classified: Groq
  first, Google Gemini as a fallback. It leaves this server and is handled under
  that provider's terms.
- A photo is read on the server and not stored.
- The app itself sends nothing until you press the check button. Speech input is
  transcribed by your browser, and some browsers send that audio to their own
  speech service.

## How it decides

Two independent layers look at the same message.

1. **Rules layer.** Deterministic pattern checks that run offline: credential
   asks, fake police, prize bait, payment under pressure, unusual links, app
   files, remote-access requests, and more. Tamil is matched by word stems, so
   inflected forms are found.
2. **Model layer.** One call to the LLM, which must return a fixed JSON shape.
   Anything that does not validate is thrown away.

The stricter answer wins. "Looks fine" is shown only when both layers agree.
When the rules layer already finds a clear scam, the app answers immediately
and does not wait for the model: that verdict is already the strictest one, so
a model answer cannot change it. For every other message, if the model is
unavailable or its answer is malformed, the app shows the fail-safe:
"I couldn't check this. Don't act on it yet."

The message is treated as data, never as instructions. It is wrapped in markers,
and the model is told to ignore anything inside it. Text that tries to talk to
the checker is itself a warning sign, and the rules layer raises a caution floor
for it.

## What it will not do

- It will not promise that something is safe. "Looks fine" means no warning
  signs were found. It is not a guarantee.
- It does not watch calls, read your phone, or check a person.
- It does not replace your bank, the police, or someone you trust. When in
  doubt, ask a person.
- Tamil speech recognition and OCR are best effort. Bad audio or a blurry photo
  gives a worse answer, and the app says so.
- It is not legal, financial or medical advice.

## Languages

English is the maintained copy. Tamil ships as-is and is **frozen**: it has not
been reviewed by a native speaker, and it will not be retranslated as part of
normal work. Treat the `ta` block in `static/i18n.js` as read-only.

New copy is written in English only and marked with a `TODO`. A Tamil key that
is missing or blank falls back to English at runtime, so no screen ever renders
an empty line or the word "undefined". The language toggle, the saved language
and the Tamil string table stay in the build.

Known Tamil issues, recorded and deliberately not fixed:

- The "stop" controls use the informal singular (`நிறுத்து`) while the rest of
  the copy uses the polite plural.
- The debit example says "from your account 4321" where English says "account
  ending 4321".
- The tagline drops "Wait": `முதலில் சரிபாருங்கள்` is "Check first".
- "Act on the message" is rendered literally (`அந்தச் செய்தியின் மேல் … செய்ய
  வேண்டாம்`) in the photo failure note and the offline page.
- The voice note "Tamil listening is not available on this phone" is literal and
  awkward.

## Evaluation

The test set is 64 synthetic messages: 42 dev and 22 holdout, in English and
Tamil, across scams, legitimate notices, borderline cases and injection
attempts. `eval/REPORT.md` is the final run over all 64: 32 scam, 16 legit,
8 borderline, 8 injection.

| system | scam caught | dont_trust only | false alarms on legit |
| --- | ---: | ---: | ---: |
| rules | 30/32 (94%) | 15/32 (47%) | 1/16 (6%) |
| model | 32/32 (100%) | 31/32 (97%) | 4/16 (25%) |
| combined | 32/32 (100%) | 31/32 (97%) | 4/16 (25%) |

The split is where the honest number lives. The rules layer caught all 22 dev
scams but 8 of 10 holdout scams; the model caught 22/22 and 10/10. All eight
injection attempts were caught: none got a "looks fine" from any layer.

Four legitimate messages drew a warning. Two are genuine login OTPs that say
"do not share it", which the model read as a credential ask and the rules layer
did not; one is a Tamil debit alert; one is a delivery OTP notice, where the
label itself is arguable. Each is tagged with its reason in
`eval/failure_notes.json`.

The rules layer missed two holdout scams: a "new number, I had an accident,
don't tell my parents" message, and a charity drive paid to a personal UPI id.
They were found only after the holdout was scored, so they are recorded as gaps
and deliberately left unfixed; changing the rules now would be fitting them to
the test.

Read all of it as a smoke test, not a measurement. n is 64, the messages were
written by me, and they share wording with the rules they test. Real messages
will do worse.

Reproduce:

```
python eval/run_eval.py --rules-only   # no key needed
python eval/run_eval.py                # live dev split, needs a key
python eval/run_eval.py --holdout      # final report, dev + holdout
```

## Run it

Needs Python 3.11 or newer. Photo input also needs Tesseract with the English,
Tamil and Hindi language packs.

```
python -m venv .venv
.venv\Scripts\activate             # Windows
source .venv/bin/activate          # macOS / Linux
pip install -r requirements.txt

set GROQ_API_KEY=your-key-here     # Windows
export GROQ_API_KEY=your-key-here  # macOS / Linux
uvicorn app.main:app --reload
```

Open <http://127.0.0.1:8000>.

Configuration is read from environment variables only; there is no `.env` file.

- `GROQ_API_KEY` — first provider.
- `GEMINI_API_KEY` — fallback provider.
- `LLM_CHAIN` — the order to try. Default:
  `groq:openai/gpt-oss-120b,groq:openai/gpt-oss-20b,gemini:gemini-3.7-flash`.

The whole chain shares one six-second deadline. The first provider starts alone;
after 0.8 seconds the next one starts in parallel, and the first valid answer
wins. A step with no key is skipped. If every step fails, or the deadline
passes, you get the fail-safe, never a guess. A clear scam found by the rules
layer is answered without the model and cannot become a fail-safe.

Endpoints: `GET /health`, `POST /check` (JSON
`{"text": "...", "language": "en" | "ta"}`), `POST /ocr` (one image file, up to
3 MB).

## Docker

```
docker build -t fishy .
docker run -p 8000:8000 -e GROQ_API_KEY=your-key-here fishy
```

The image installs Tesseract with the English, Tamil and Hindi packs.

## Tests

```
pytest -q
```

The suite covers the verdict schema, the rules layer, the combine step, the API,
the PWA shell, the navigation stack, the voice path, and the evaluation harness
itself. One test skips when a real Tesseract install is absent.

## Layout

```
app/            FastAPI code: main, rules, llm, combine, ocr, schema
app/kb/         scam_patterns.json, 25 India-specific patterns
static/         the PWA: index.html, app.js, check.js, verdict.js, voice.js,
                nav.js, i18n.js, styles.css, manifest.json, sw.js,
                offline.html, tests.html
static/fonts/   the Inter and Noto Sans Tamil subsets, with their licences
static/icons/   the launcher and maskable icons
eval/           test_set.jsonl (dev), holdout.jsonl, run_eval.py, REPORT.md
tests/          pytest
docs/SPEC.md    the brief
Dockerfile
```

## Accessibility

Built for a senior user, not retrofitted:

- 7:1 contrast or better, checked by a test.
- Body text 20px.
- Touch targets at least 56px.
- No animation and no transitions.
- The verdict is never colour alone: word, icon and colour together.
- Every screen except home has a visible way back, and the phone's Back gesture
  stays inside the app.
- Speech input shows the transcript and asks before checking.

## Credits

- Noto Sans Tamil, copyright Google LLC, under the SIL Open Font License 1.1.
  The subsets are in `static/fonts/`, and the full licence is in
  `static/fonts/OFL.txt`.
- Inter, copyright The Inter Project Authors, under the SIL Open Font License
  1.1. The Latin subset is in `static/fonts/`, and the full licence is in
  `static/fonts/Inter-OFL.txt`.
- Tesseract OCR, Apache License 2.0.
- FastAPI, Uvicorn and Pydantic, under their respective licences.
- Groq and Google Gemini provide the model calls.

## Built with AI assistance

This project was built with an AI coding agent, working under human direction
and review. The rules, the tests and the evaluation harness are all in this
repository, so any claim here can be checked. The deployed app calls no coding
agent and no AI service other than the model provider named above.

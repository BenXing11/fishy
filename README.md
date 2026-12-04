# Fishy?

**Wait, Check First.**

A scam checker for older people in India. You paste a message, take a photo of
it, or say what happened, and you get one calm answer in English or தமிழ்:
should I trust this, why, and what do I do next.

Demo: <https://fishy-lwi1.onrender.com> — a free instance that sleeps when idle,
so the first load can take a minute.

## What it does

- Three big buttons: Paste, Photo, Speak.
- A photo is read with OCR. Speech is shown back as a transcript, and you
  confirm it before anything is checked.
- The answer is one verdict card: **Don't trust**, **Be careful**, or
  **Looks fine**. Word, icon and colour together, one reason, one next step.
- The verdict is read aloud, with a replay button.
- On "Don't trust", "Tell my family" opens a prefilled WhatsApp message. It
  never contains a phone number.
- English and தமிழ், with a larger-text toggle.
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

The stricter answer wins. "Looks fine" is shown only when both layers agree. If
the model is unavailable, or its answer is malformed, the app shows the
fail-safe: "I couldn't check this. Don't act on it yet."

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

## Evaluation

The test set is 64 synthetic messages: 42 dev and 22 holdout, in English and
Tamil, across scams, legitimate notices, borderline cases and injection
attempts.

Only the dev split has been scored. The holdout has not been read, so there is
no final number yet.

From `eval/results/dev-2026-12-04-c891891.md` (42 cases: 22 scam, 10 legit,
5 borderline, 5 injection):

| system | scam caught | dont_trust only | false alarms on legit |
| --- | ---: | ---: | ---: |
| rules | 22/22 (100%) | 11/22 (50%) | 1/10 (10%) |
| model | 22/22 (100%) | 20/22 (91%) | 2/10 (20%) |
| combined | 22/22 (100%) | 20/22 (91%) | 2/10 (20%) |

All five injection attempts were caught: none of them got a "looks fine" from
any layer. The one rules false alarm is a real delivery OTP notice, which says
"share OTP" and is flagged on purpose; that label is arguable and is recorded
as such.

Read that as a smoke test, not a measurement. n is 42, the messages were written
by the team, and they share wording with the rules they test. Real messages will
do worse.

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

A step with no key is skipped. If every step fails you get the fail-safe, never
a guess.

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
static/         the PWA: index.html, app.js, i18n.js, styles.css, sw.js
eval/           test_set.jsonl (dev), holdout.jsonl, run_eval.py, results/
tests/          pytest
docs/SPEC.md    the brief
Dockerfile
```

## Accessibility

Built for a senior user, not retrofitted:

- 7:1 contrast or better, checked by a test.
- Body text 20px, with a larger-text toggle.
- Touch targets at least 56px.
- No animation and no transitions.
- The verdict is never colour alone: word, icon and colour together.
- Every screen has a visible way back, and the phone's Back gesture stays inside
  the app.
- Speech input shows the transcript and asks before checking.

## Credits

- Noto Sans Tamil, copyright Google LLC, under the SIL Open Font License 1.1.
  The subsets are in `static/fonts/`, and the full licence is in
  `static/fonts/OFL.txt`.
- Tesseract OCR, Apache License 2.0.
- FastAPI, Uvicorn and Pydantic, under their respective licences.
- Groq and Google Gemini provide the model calls.

## Built with AI assistance

This project was built with an AI coding agent, working under human direction
and review. The rules, the tests and the evaluation harness are all in this
repository, so any claim here can be checked. The deployed app calls no coding
agent and no AI service other than the model provider named above.

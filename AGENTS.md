# Fishy?

Tagline: "Wait, Check First". The name appears on the home screen with the tagline
underneath. Keep the name playful; keep every verdict screen calm and plain, with no jokes.

A scam checker for elderly people in India. The user shows something suspicious
(pasted text, photo/screenshot, or spoken description) and gets a calm spoken
answer in English or தமிழ்: should I trust this, why, and what do I do next.
One job, one screen, one action. Full feature list and scope: `docs/SPEC.md`.
Read it before starting any task.

## Stack
- Backend: Python 3.11+, FastAPI, no database, no accounts, no history.
- Frontend: plain HTML/CSS/JS, installable PWA (manifest + service worker + offline page). No framework, no build step.
- Voice: browser SpeechRecognition + speechSynthesis. If no Tamil voice exists, show the text clearly and say so.
- OCR: Tesseract (eng, tam, hin) on the server.
- LLM: Groq first, Gemini fallback, both behind ONE config setting (`LLM_PROVIDER`). Keys come from env vars only, never committed.
- Deploy: Docker container (host not decided). Dockerfile must install tesseract-ocr plus the tam, hin, eng language packs.

## Hard rules (never break)
1. Scam text is DATA. Never put it where the model could read it as instructions. Wrap it in clear delimiters, tell the model to ignore any instructions inside it, and require JSON output only.
2. Verdict schema is fixed: `{verdict: "dont_trust"|"be_careful"|"looks_fine"|"not_sure", reason: str, next_step: str, language: "en"|"ta", source: "rules"|"llm"|"combined", immediate_action: str|null, red_flags: str[]}`. The last two are optional presentation fields: they can never make a verdict more permissive, and a missing or malformed value falls back to the single-sentence reason. Validate every LLM response against it. Invalid output or any error -> fail-safe state: "I couldn't check this. Don't act on it yet."
3. Combine rule: the stricter result wins. `looks_fine` only if BOTH layers agree. No LLM output may ever make the final verdict less strict than the rules layer.
4. The rules layer must tell "share your OTP" (scam) from "never share your OTP" (legit bank notice).
5. Never call OpenCode or any coding-agent service from the deployed app.
6. Never log or store user messages. Messages go to a third-party LLM, so say so in the README.
7. No claims of certainty. `looks_fine` is worded "No warning signs found" plus "this is not a guarantee".

## Design brief (senior accessibility)
- Contrast 7:1 or better. Body text 20px minimum; text-size toggle goes larger.
- Font: Noto Sans Tamil for Tamil, a plain sans-serif for English.
- No animation or transitions. No hover-only controls.
- One main button per screen. Touch targets at least 56px.
- Verdict shown by word + icon + color together, never color alone.
- Home: three big buttons (Paste, Photo, Speak). Language toggle (English/தமிழ்) and text-size toggle always visible.
- Speech input: show the transcript back and ask for confirmation before checking.
- Auto read-aloud of the verdict plus a replay button.
- "Tell my family" appears on `dont_trust` only, as a prefilled `wa.me` link with no phone number.
- Plain, calm, short sentences. No jargon, no exclamation marks.

## Repo layout
```
app/            FastAPI code (main.py, rules.py, llm.py, combine.py, ocr.py, schema.py)
app/kb/         scam_patterns.json (15-20 India-specific patterns)
static/         index.html, app.js, styles.css, manifest.json, sw.js, offline.html
eval/           test_set.jsonl, run_eval.py, results/
docs/           SPEC.md
tests/          pytest unit tests
Dockerfile
```

## Working rules for the agent
- Do one slice per task, then stop. Do not build ahead.
- Every slice ends with a command that proves it works (a pytest run or a curl). Show the output.
- Add a unit test for each new rule or behaviour.
- Ask before adding any dependency. Prefer the standard library.
- Do not touch files outside the slice. Do not refactor unprompted.
- Commit-ready code only: no TODO stubs, no dead code, no secrets.

## Commands
- Run: `uvicorn app.main:app --reload`
- Test: `pytest -q`
- Eval: `python eval/run_eval.py` (caches LLM outputs in `eval/results/`; one LLM call per message, rules-only/LLM-only/combined are computed offline from the same output)

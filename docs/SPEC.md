# Fishy? (tagline: "Wait, Check First") - Spec

## The idea
A scam checker for elderly people. They show it anything suspicious (a text, a screenshot, or something they were told on a call) and get a calm, spoken answer in their own language (English or தமிழ்): should I trust this, why, and what do I do next.
It is a single-purpose tool, not a feature pile: one job, one screen, one action.

## Must-have features
1. Home screen with three big buttons: Paste, Photo, Speak.
2. Language toggle (English/தமிழ்) and text-size toggle.
3. Paste text; photo -> OCR; speech -> transcript shown back for confirmation.
4. Verdict card with three states (Don't trust / Be careful / Looks fine), a one-sentence reason, and one next step.
5. Auto read-aloud plus a replay button.
6. "Not sure, ask someone you trust" state.
7. "Tell my family" button on high risk only, opening a prefilled WhatsApp message (wa.me link, no phone number).
8. Fail-safe error state: "I couldn't check this. Don't act on it yet."
9. "Try an example" buttons for the demo.

## Cut (out of scope)
Accounts, history, dashboards, live-call mode, practice mode. A native Android app is "future work" only.

## How it works
- Rules layer: cheap pattern checks (OTP requests, "digital arrest", urgency plus secrecy, odd links).
- LLM layer: classifies against a hand-written knowledge base of 15 to 20 India-specific scam patterns.
- Combine: the stricter result wins, and "safe" requires both layers to agree.
- Injection defense: scam text is treated strictly as data, since it may try to instruct the model.

## Framework
- App: installable web app (PWA), Python FastAPI backend, plain HTML/JS frontend, no database.
- Voice: browser speech recognition and speech synthesis (free).
- OCR: Tesseract (English/Tamil/Hindi).
- LLM: free-tier API (Groq first, Gemini as fallback) behind one config line. Check current limits and Tamil quality before relying on them.
- Family alert: WhatsApp click-to-chat link.
- Deploy: Docker container; host not decided yet.

## Tools and skills
- OpenCode Go is the builder, not the runtime. Do not call it from the deployed app.
- Skills live in `.opencode/skills/<name>/SKILL.md`.
- Install: Material/WCAG rules from `ehmo/platform-design-skills`, and the `progressive-web-app` skill.
- Skip: taste-style design skills, accessibility-agents, chisel, skill-eval tools.
- Vet any community skill before installing.

## Evaluation (the 20%)
About 60 synthetic messages (scams, legitimate bank/OTP notices, borderline cases, injection attempts) in English and Tamil. Compare rules-only, LLM-only, and combined. Report scam catch rate and false alarms, 2 to 3 failure cases, and notes from testing with one older person.

## Schedule
- Days 1-2: knowledge base, test set, text verdict pipeline
- Day 3: voice in/out, OCR
- Day 4: senior-friendly UI, WhatsApp alert, deploy
- Day 5: run evaluation, fix failures
- Day 6: user test, README, limitations
- Day 7: demo video, screenshots, credits and AI-assistance disclosure, submit early

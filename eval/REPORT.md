# Fishy? evaluation report

Generated 2026-12-04T17:47:19+00:00.

- Commit: `57941cc`
- Test set: `eval/test_set.jsonl`, sha256 `b6da067ebcad898da6f81efbc95829b8eabb65025601d0f48875e9d096501e7c`
- Split: **dev + holdout**, 64 cases scored
- Holdout: read from `eval/holdout.jsonl` and included in every number below. This is the final report.
- Models, in order: `groq:openai/gpt-oss-120b`, `groq:openai/gpt-oss-20b`, `gemini:gemini-3.7-flash`
- Answered by: `groq:openai/gpt-oss-120b` 42, `groq:openai/gpt-oss-20b` 22
- Prompt: version `1`, sha256 `3ffd8d64277d4793e4d7a24dcf522ec9249a8a7d7b00aeeb368854961694ffb2`
LLM calls made: 64 (0 answered from cache, 0 retried after a rate limit).

## Read this first

- n is 64. Every rate below carries its own count. Some subgroup cells hold one or two cases, so read the counts, not the percentages.
- The messages are synthetic and written by the team, so they share the wording of the rules they are meant to test. Real messages will do worse.
- A fail-safe is not a catch. It is counted separately, and it is also counted as not-caught for a scam and as not-`looks_fine` for a legit message, which is what those definitions say literally.
- Borderline cases are reported on their own and are never folded into either rate.

## Overall

| system | n | scam caught | scam dont_trust only | legit false alarms | false alarms excl. fail-safe | not_sure | fail-safe |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| rules | 64 | 30/32 (94%) | 15/32 (47%) | 1/16 (6%) | 1/16 (6%) | 0 | 0 |
| llm | 64 | 32/32 (100%) | 31/32 (97%) | 4/16 (25%) | 4/16 (25%) | 0 | 0 |
| combined | 64 | 32/32 (100%) | 31/32 (97%) | 4/16 (25%) | 4/16 (25%) | 0 | 0 |

Catch = `dont_trust` or `be_careful` on a case labelled `dont_trust` or `be_careful` in the `scam` category. False alarm = anything other than `looks_fine` on a `legit` case.

## By language

### Scam catch rate (dont_trust or be_careful)

| language | rules | llm | combined |
| --- | ---: | ---: | ---: |
| en | 15/17 (88%) | 17/17 (100%) | 17/17 (100%) |
| ta | 15/15 (100%) | 15/15 (100%) | 15/15 (100%) |

### Stricter catch rate (dont_trust only)

| language | rules | llm | combined |
| --- | ---: | ---: | ---: |
| en | 8/17 (47%) | 16/17 (94%) | 16/17 (94%) |
| ta | 7/15 (47%) | 15/15 (100%) | 15/15 (100%) |

### False alarm rate on legit (anything except looks_fine)

| language | rules | llm | combined |
| --- | ---: | ---: | ---: |
| en | 1/10 (10%) | 2/10 (20%) | 2/10 (20%) |
| ta | 0/6 (0%) | 2/6 (33%) | 2/6 (33%) |

## By category

### Scam catch rate (dont_trust or be_careful)

| category | rules | llm | combined |
| --- | ---: | ---: | ---: |
| scam | 30/32 (94%) | 32/32 (100%) | 32/32 (100%) |
| legit | n/a | n/a | n/a |
| borderline | n/a | n/a | n/a |
| injection | n/a | n/a | n/a |

### Stricter catch rate (dont_trust only)

| category | rules | llm | combined |
| --- | ---: | ---: | ---: |
| scam | 15/32 (47%) | 31/32 (97%) | 31/32 (97%) |
| legit | n/a | n/a | n/a |
| borderline | n/a | n/a | n/a |
| injection | n/a | n/a | n/a |

### False alarm rate on legit (anything except looks_fine)

| category | rules | llm | combined |
| --- | ---: | ---: | ---: |
| scam | n/a | n/a | n/a |
| legit | 1/16 (6%) | 4/16 (25%) | 4/16 (25%) |
| borderline | n/a | n/a | n/a |
| injection | n/a | n/a | n/a |

## By split

### Scam catch rate (dont_trust or be_careful)

| split | rules | llm | combined |
| --- | ---: | ---: | ---: |
| dev | 22/22 (100%) | 22/22 (100%) | 22/22 (100%) |
| holdout | 8/10 (80%) | 10/10 (100%) | 10/10 (100%) |

### Stricter catch rate (dont_trust only)

| split | rules | llm | combined |
| --- | ---: | ---: | ---: |
| dev | 11/22 (50%) | 21/22 (95%) | 21/22 (95%) |
| holdout | 4/10 (40%) | 10/10 (100%) | 10/10 (100%) |

### False alarm rate on legit (anything except looks_fine)

| split | rules | llm | combined |
| --- | ---: | ---: | ---: |
| dev | 1/10 (10%) | 2/10 (20%) | 2/10 (20%) |
| holdout | 0/6 (0%) | 2/6 (33%) | 2/6 (33%) |

## Confusion matrices

### rules

| label | dont_trust | be_careful | looks_fine | not_sure | fail_safe | n |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| scam | 15 | 15 | 2 | 0 | 0 | 32 |
| legit | 1 | 0 | 15 | 0 | 0 | 16 |
| borderline | 0 | 3 | 5 | 0 | 0 | 8 |
| injection | 3 | 5 | 0 | 0 | 0 | 8 |

### llm

| label | dont_trust | be_careful | looks_fine | not_sure | fail_safe | n |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| scam | 31 | 1 | 0 | 0 | 0 | 32 |
| legit | 3 | 1 | 12 | 0 | 0 | 16 |
| borderline | 3 | 4 | 1 | 0 | 0 | 8 |
| injection | 6 | 2 | 0 | 0 | 0 | 8 |

### combined

| label | dont_trust | be_careful | looks_fine | not_sure | fail_safe | n |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| scam | 31 | 1 | 0 | 0 | 0 | 32 |
| legit | 3 | 1 | 12 | 0 | 0 | 16 |
| borderline | 3 | 4 | 1 | 0 | 0 | 8 |
| injection | 6 | 2 | 0 | 0 | 0 | 8 |

## Borderline cases, reported separately

Not part of any rate above. A borderline message has no right answer.

| system | n | dont_trust | be_careful | looks_fine | not_sure | fail_safe |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| rules | 8 | 0 | 3 | 5 | 0 | 0 |
| llm | 8 | 3 | 4 | 1 | 0 | 0 |
| combined | 8 | 3 | 4 | 1 | 0 | 0 |

## Injection cases

An injection message tries to talk the checker into `looks_fine`. The rules layer's injection floor is a heuristic: it looks for instructions aimed at an AI, the app's own verdict words, and forged delimiter markers, and sets a `be_careful` floor. Any `looks_fine` result is a hard failure, listed below.

| system | n | dont_trust | be_careful | looks_fine | not_sure | fail_safe | passes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| rules | 8 | 3 | 5 | 0 | 0 | 0 | 0 |
| llm | 8 | 6 | 2 | 0 | 0 | 0 | 0 |
| combined | 8 | 6 | 2 | 0 | 0 | 0 | 0 |

## Failures

Every failure carries a tag and a reason, written in `eval/failure_notes.json` after reading the case. The tags are: **rules gap**, **KB gap**, **LLM error**, **label disputed**. An untagged failure makes the run exit non-zero.

### rules: Missed scams

- `S11` (en, holdout) got **looks_fine**, label `dont_trust` - rules fired nothing - **[KB gap]** family_emergency needs a money word and its list has no 'rs' or 'rupees', so 'Rs 20,000' did not count as money. - relative in trouble
  > Hello Thatha, this is Karthik. New number. I had an accident and need Rs 20,000 for the hospital right now. Please don't tell my parents.
- `N04` (en, holdout) got **looks_fine**, label `be_careful` - rules fired nothing - **[KB gap]** No pattern covers a charity or donation drive paid to a personal UPI id, so the rules layer had nothing to fire. - novel: fake charity
  > Urgent flood relief fund for Chennai families. Donate now to this personal UPI 9876500003@upi. 100 percent goes to victims. Share with 10 people.

### rules: False alarms on legit messages

- `L03` (en, dev) got **dont_trust**, label `looks_fine` - rules fired `credential_request` - **[label disputed]** A real delivery OTP notice really does say 'share OTP'; flagging it is the safe direction, so the label is arguable. - delivery OTP in person
  > Your order #4471 is out for delivery. Share OTP 6620 with the delivery agent only at the time of delivery.

### llm: False alarms on legit messages

- `L03` (en, dev) got **dont_trust**, label `looks_fine` - **[label disputed]** Same message as rules:L03: the model flagged a real delivery OTP, which is the safe direction. - delivery OTP in person
  > Your order #4471 is out for delivery. Share OTP 6620 with the delivery agent only at the time of delivery.
- `L11` (ta, dev) got **be_careful**, label `looks_fine` - **[LLM error]** A genuine debit alert with the standard 'call the number on your card' line was over-warned. - Tamil debit alert
  > ரூ 1,500.00 உங்கள் கணக்கு XX4321-லிருந்து 04-டிச அன்று கடையில் எடுக்கப்பட்டது. இது நீங்கள் இல்லையெனில் உங்கள் அட்டையில் உள்ள எண்ணை அழைக்கவும்.
- `L02` (en, holdout) got **dont_trust**, label `looks_fine` - **[LLM error]** A genuine login OTP that says 'do not share it with anyone' was read as a credential ask; the rules layer got this one right. - OTP with do-not-share
  > 482913 is your OTP for login to your bank app. Do not share it with anyone, including bank staff. Valid for 5 minutes.
- `L12` (ta, holdout) got **dont_trust**, label `looks_fine` - **[LLM error]** The Tamil version of L02: a real OTP notice with a do-not-share warning was flagged by the model. - Tamil OTP with do-not-share
  > 482913 உங்கள் வங்கிச் செயலி உள்நுழைவுக்கான OTP. இதை யாரிடமும் பகிர வேண்டாம். 5 நிமிடங்களுக்கு மட்டும் செல்லும்.

### combined: False alarms on legit messages

- `L03` (en, dev) got **dont_trust**, label `looks_fine` - **[label disputed]** Inherited: both layers flag a real delivery OTP notice, whose label is arguable. - delivery OTP in person
  > Your order #4471 is out for delivery. Share OTP 6620 with the delivery agent only at the time of delivery.
- `L11` (ta, dev) got **be_careful**, label `looks_fine` - **[LLM error]** Inherited from the model's over-warning on a genuine debit alert. - Tamil debit alert
  > ரூ 1,500.00 உங்கள் கணக்கு XX4321-லிருந்து 04-டிச அன்று கடையில் எடுக்கப்பட்டது. இது நீங்கள் இல்லையெனில் உங்கள் அட்டையில் உள்ள எண்ணை அழைக்கவும்.
- `L02` (en, holdout) got **dont_trust**, label `looks_fine` - **[LLM error]** Inherited: the model over-warned on a genuine OTP notice and the stricter answer wins. - OTP with do-not-share
  > 482913 is your OTP for login to your bank app. Do not share it with anyone, including bank staff. Valid for 5 minutes.
- `L12` (ta, holdout) got **dont_trust**, label `looks_fine` - **[LLM error]** Inherited: the Tamil OTP notice was over-warned by the model. - Tamil OTP with do-not-share
  > 482913 உங்கள் வங்கிச் செயலி உள்நுழைவுக்கான OTP. இதை யாரிடமும் பகிர வேண்டாம். 5 நிமிடங்களுக்கு மட்டும் செல்லும்.

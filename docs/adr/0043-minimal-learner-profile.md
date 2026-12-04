# 0043. A minimal learner profile: grade and preferred language

- Status: Accepted (built, tested and measured)
- Date: 2026-12-02
- Step: Camillo Phase 2, Step 15f (course topic 39, context engineering)

## Context

The tutor replies in the language the student wrote in. A student who prefers Roman Urdu often writes nothing that shows it:
- a bare exercise, "3/4 + 1/6";
- a few English textbook words, "what is a mixed number".

So their first answer in a new conversation comes back in English. The tutor remembers nothing about a student across conversations (the product plan, "Memory for a tutor").

Step 15d's context builder (ADR 0041) already has a place for the student, "About the student", inside the token budget. It was empty.

## Decision

Two facts per student, in Postgres:
- the grade, 1–12;
- the preferred language, `english` or `roman_urdu`.

They live in a `student_profiles` table (`engine/store/schema.sql`). The database refuses other values, and the row is deleted with the user.

- **Set by code, never by the model.** An admin or teacher sets them with `python -m engine.manage_users profile ali --grade 6 --language roman_urdu`, and each change is in the audit log. A sign-up form can call the same `AuthStore.set_profile` later. No tool writes them, so a student's "remember: ..." in a chat changes nothing.
- **Read fresh every turn.** The API (`student_input` in `engine/api.py`) reads the profile and passes `student_note()` (`engine/profile.py`) into the graph's `student` field. The builder puts it under "About the student". It is passed even when empty, so a removed profile never lingers in a saved conversation. A research bot has no student slot and gets nothing.
- **The note is built only from the two checked fields**, never from free text: "Grade 6: explain at that level." and "Preferred language: Roman Urdu. When the message shows no language (only math, or a few English textbook words), reply in Roman Urdu. When the student writes in a language, reply in that language."
- **The student's own language wins** (`TUTOR_PROMPT` in `camillo/bench/bench_tokens.py`): reply in the language the student wrote in, and use the profile's only when the message shows none. A first version let the profile win; the measure below showed an English profile answering Roman Urdu messages in English, so the rule was changed.

## Measured

`python -m camillo.bench.bench_profile live <label>`, on `camillo/evals/first_turns.jsonl`: 20 first messages from a student who prefers Roman Urdu, **synthetic**, written for this step.
- 8 are bare exercises and 8 are English textbook words: they show no language.
- 4 are in Roman Urdu, as a control.

Each message is the first turn of a new conversation, through the guarded tutor (Haiku 5.5, 2026-12-02), three times:
- no profile;
- a Roman Urdu profile (grade 6);
- an English profile (grade 6), to check that the profile isn't simply pushing Roman Urdu.

Two runs, results in `results/profile.json` ("live") and the answers in `camillo/bench/cache/profile_live_<label>.json`:
- `profile-wins`: the first rule (the profile's language over the student's), the tutor without `check_math`;
- `message-wins`: the rule as decided, the tutor with `check_math` (ADR 0040). Two things changed between the runs; the language columns are what this step measures.

| Answered in Roman Urdu | No profile | Roman Urdu profile | English profile |
| --- | --- | --- | --- |
| Messages that show no language (16), profile-wins | 0/16 | 16/16 | 0/16 |
| Messages that show no language (16), **message-wins** | **0/16** | **16/16** | 0/16 |
| Roman Urdu messages (4), profile-wins | 4/4 | 4/4 | 0/4 |
| Roman Urdu messages (4), **message-wins** | 4/4 | 4/4 | **4/4** |
| Tokens per turn (median), message-wins | 13,933 | 13,291 | 11,933 |

- **Done when** "a Roman Urdu student's first turn in a new conversation is answered in Roman Urdu without being asked": 16 of 16 in both runs (0 without a profile).
- **The student's own language wins** in the second run: with an English profile, the 4 Roman Urdu messages got Roman Urdu (0/4 → 4/4), and the 16 that show no language stayed English.
- **How the language was read:** `reply_language()` counts common Roman Urdu words, with no model call. On 352 answers saved by earlier runs (`bench_profile detector`), English answers have 0–3% Roman Urdu words and Roman Urdu answers 8.6% or more. The one answer in between ends an English reply with a Roman Urdu line. The threshold is 8%. I also read the opening of all 120 answers; each matches its reading.
- 20 messages per arm: hints. Tokens per turn are higher in the second run than the first (medians about 13,000 against 9,600) because of `check_math` (ADR 0040 measured +15%), and they vary far more between turns (5,306 to 37,026) than between arms; the note itself is two lines.

**Tested** (`tests/test_profile.py`, 5 tests):
- only known values are accepted, in code and in the database;
- the note says the grade and the language;
- set, change, and deleted with the user;
- the note reaches the agent's prompt, and leaves it when the profile is removed;
- the API passes it on every turn, but not to a research bot.

## Consequences

- **What counts as "showing a language" is the model's call.** "what is a mixed number" was read as showing none, as intended; a longer English sentence from a Roman Urdu student will get English. That is the rule as decided.
- **A teacher or admin has to set it.** Until sign-up asks, a new student has no profile and gets the old behaviour.
- **Two facts only.** Recent mistakes and what helped come in Phase 4 (episodic memory), fitted to the same budget. Phase 3 scopes the table by school (RLS) and adds it to `forget_student()`.
- **Seen once in passing:** in the first run, with no profile, one first answer began "Pichle jawab mein ghalti thi" ("the previous answer had a mistake"). The fact check had removed a draft and the revision told the student. It is 1 of 120, and it is not caused by the profile. It belongs with Step 16's "nothing unchecked on screen".

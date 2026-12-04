# 0048. Student accounts, created by an admin

- Status: Accepted (built and tested)
- Date: 2026-12-02
- Step: Camillo Phase 2, "Student accounts"

## Context

A student needs three things before their first turn:
- an account;
- the learner profile (grade and preferred language, ADR 0043), so their first answer comes in their language;
- access to the tutor.

Each was a separate command (`add-user`, `profile`, `grant`), so it was easy to forget one. The users are children, so self sign-up needs parental consent and data deletion first. That is Phase 3.

## Decision

`python -m engine.manage_users add-student <username> --grade 6 --language roman_urdu` (`add_student` in `engine/manage_users.py`):
- **Creates a member account.** The password is typed without echo, or read with `--password-stdin` for scripts, never taken as an argument.
- **Sets the profile.**
- **Grants the tutor**, `camillo_tutor` (another bot with `--bot`, repeatable).
- **Audits each part:** `user.create`, `profile.set`, `access.grant`.

The grade, the language and the bots are checked before anything is written, so a bad value creates nothing.

## Tested

`tests/test_student_accounts.py`, 3 tests:
- **The account:** a student made with `add_student` is a member, has the profile, and may use only the tutor.
- **Bad values:** grade 13, the language "french" and an unknown bot each create no account.
- **Through the real API:** the student signs in, sees only the tutor, and sends a first message. The turn's graph is a stand-in that answers with the note it was given, and the answer holds "Grade 6" and "Preferred language: Roman Urdu". The stream has no tokens, because a student gets checked answers only (ADR 0045).

This is the plan's "done when": "a student created with Roman Urdu gets the profile on their first turn". The plan sets no number of its own: Step 15f's numbers cover it.

**Seen in a browser** (2026-12-02, one try, not a measurement), with the app in the Codespace and port 5173 forwarded to `localhost`. A test student made with `add-student` (grade 6, Roman Urdu) signed in and saw only the Camillo Math Tutor. They asked "2/3 + 1/4 kitna hota hai?" and saw:
- "Message received", "Working on the answer", "Checking the answer";
- then one answer, about 40 s after sending: in Roman Urdu, with the method and the first step, a question back instead of the result, and four textbook pages as sources.

## Consequences

- **Accounts come from an admin, on the command line.** A teacher's screen for this comes with Phase 3's roles per school.
- **The test student's password** was generated in the Codespace and kept in `camillo/bench/cache/demo_student.txt` (git-ignored), not in the repo.

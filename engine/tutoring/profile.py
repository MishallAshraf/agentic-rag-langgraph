"""The minimal learner profile: grade and preferred language (Camillo Phase 2, Step 15f; topic 39).

A student who prefers Roman Urdu often types an exercise ("3/4 + 1/6") or a textbook term
("what is a mixed number?") with nothing that shows their language. The tutor replies in the
language the student wrote in, so their first answer comes back in English.

The profile fixes that with two facts, kept in Postgres (engine/storage/sql/schema.sql):
- the grade (1-12);
- the preferred language: english or roman_urdu.

They are set by code: an admin or teacher with `python -m engine.users.manage_users profile`, or a
sign-up form later. The model never writes them, so a student message can't change them
(a "remember: ..." in a chat is only a message).

Each turn the API reads the profile and passes student_note() into the graph's `student` field;
the Step 15d context builder puts it in the agent's prompt under "About the student", inside
the token budget. The note is made only from the validated fields, never from free text.
"""

from dataclasses import dataclass

LANGUAGES = {"english": "English", "roman_urdu": "Roman Urdu"}
GRADES = range(1, 13)


@dataclass(frozen=True)
class Profile:
    grade: int | None = None
    language: str | None = None

    def __post_init__(self):
        if self.grade is not None and self.grade not in GRADES:
            raise ValueError(f"grade must be 1-12, not {self.grade}")
        if self.language is not None and self.language not in LANGUAGES:
            raise ValueError(f"language must be one of {sorted(LANGUAGES)}, not {self.language!r}")


def student_note(profile: Profile | None) -> str:
    """What the agent is told about the student; empty when nothing is known."""
    if profile is None:
        return ""
    lines = []
    if profile.grade is not None:
        lines.append(f"Grade {profile.grade}: explain at that level.")
    if profile.language is not None:
        name = LANGUAGES[profile.language]
        # The student's own language wins: the preferred one is for messages that show none.
        lines.append(f"Preferred language: {name}. When the message shows no language (only math, or a few "
                     f"English textbook words), reply in {name}. When the student writes in a language, "
                     f"reply in that language.")
    return "\n".join(lines)

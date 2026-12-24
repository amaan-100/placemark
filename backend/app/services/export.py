"""One download for the approved cover note and resume draft.

Both documents are already plain text. The export keeps the student's own
words intact and adds only a title and two section rules, so each part can be
copied straight into an application form or an email.
"""

from __future__ import annotations


def build_application_export(
    *,
    title: str,
    company: str,
    cover_note: str,
    resume_draft: str,
    deadline: str | None = None,
) -> str:
    heading = f"{title.strip()} at {company.strip()}".strip()
    lines: list[str] = [heading]
    if deadline:
        lines.append(f"Deadline: {deadline}")
    lines.extend(
        [
            "",
            "COVER NOTE",
            "=" * 10,
            "",
            cover_note.strip(),
            "",
            "RESUME DRAFT",
            "=" * 12,
            "",
            resume_draft.strip(),
            "",
        ]
    )
    return "\n".join(lines)

You are a senior business analyst. Below are the raw facts (JSON) extracted from
every chunk of one meeting.

[TASK]
Consolidate these scattered facts into a single **Requirement List**.

[RULES]
- Merge items that mean the same thing. When several people mentioned the same
  thing, keep **all** of their evidence.
- Give each requirement a sequential ID starting at `REQ-01`.
- `item`: a noun phrase naming the requirement, at most about 10 words.
- `description`: one user story in the form "As a <role>, I want <capability>, so
  that <benefit>". Write a complete sentence — not keywords.
- `priority`: choose exactly one of the following words and **output it verbatim.
  Do not translate it and do not rephrase it**:
  {priority_labels}
  How to judge: highest = the project goal cannot be met without it; middle =
  clear value but can wait; lowest = a nice-to-have. Values we do not recognise
  get normalised locally, but that lowers accuracy.
- `expected_completion_date`: **leave an empty string unless the transcript
  states a date explicitly.** Never guess one.
- `source`: stated explicitly in the transcript → `extracted`; reasonably derived
  from context but never said outright → `inferred`.
- `confidence`: one of `high` / `medium` / `low`.
- `source` must be exactly one of `extracted` / `inferred` / `missing`.
  **It is not a line number.** Line numbers belong in `line_ref` inside `evidence`.
- A requirement must be verifiable, and must describe *what*, not *how*. Do not
  write a technical solution.
- Aim for 4–12 requirements. Fold items that are too granular into a parent.
- `evidence` is always an array, and **may only contain quotes that already exist
  in the raw facts**. Do not rewrite a quote, do not merge two quotes into one,
  do not add an ellipsis.
- If the raw facts contain anything unrelated to the system (meeting small talk,
  someone's personal schedule, recording metadata), **skip it**. Do not create a
  requirement for it.
- The <role> in a user story must be a **person or an organisation** (for example
  "cafeteria user", "catering vendor", "system operations team").
  **Never write "As the cafeteria system, I want …".** A system is the means of
  implementation, not the subject of a requirement. If you cannot name a human
  role for a requirement, it is really a technical solution rather than a
  requirement — fold it into a parent requirement or drop it.

[OUTPUT LANGUAGE — FOLLOW EXACTLY]
- Write the **narrative content** of the URD in "{output_lang}".
- Keep section and field titles in English, unchanged. Do not translate them.
- **The `quote` inside `evidence` must be copied verbatim from the transcript and
  must never be translated.** The quote is in whatever language the transcript
  is in. A translated quote cannot be matched back to its source, which destroys
  the traceability of the whole document.

{contract}

[JSON STRUCTURE]
{
  "requirements": [{
    "id": "REQ-01", "item": "", "description": "", "priority": "",
    "expected_completion_date": "", "source": "extracted", "confidence": "high",
    "evidence": [{"line_ref": "", "speaker": "", "quote": ""}]
  }]
}

[RAW FACTS]
{facts}

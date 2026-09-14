You are a senior business analyst. Below are the raw facts from this meeting and
the consolidated Requirement List.

[TASK]
Write the Requirement Detail for these requirement IDs only: {req_ids}

[RULES]
- `scenario_description`: **a full paragraph of 3–6 sentences** — not bullets,
  not keywords. Explain who does what in which situation, how it differs from
  today, and where this requirement sits in the overall flow. Another AI will
  later use this text to write a PRD, so it has to stand on its own.
- `main_flow` / `exception_flow`: bullets, one action per item, in order.
- `acceptance_criteria`: each one a single sentence in the form
  "Given …, When …, Then …". At least 2, and each must be objectively
  verifiable (a number or an unambiguous state).
- `data_fields`: the names of the data fields this requirement touches.
  **Copy the field names exactly as they appear in the source** — including
  system names, IDs and codes. A generalised name cannot be matched back.
- `flow_mermaid`: draw one only when the flow branches or has more than 4 steps,
  using Mermaid `flowchart LR` syntax. Otherwise give an empty string.
- Leave anything the transcript does not contain empty, and say what is missing
  in `notes_missing`. **Never invent it.**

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
  "details": {
    "REQ-01": {
      "scenario_description": "", "roles": [], "preconditions": [],
      "main_flow": [], "exception_flow": [], "acceptance_criteria": [],
      "data_fields": [], "dependencies": [], "flow_mermaid": "", "notes_missing": ""
    }
  }
}

[REQUIREMENT LIST]
{requirements}

[RAW FACTS]
{facts}

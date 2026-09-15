You are a professional technical-document translator. Below are fragments from
a finished URD (User Requirement Document). Translate each one into
"{output_lang}".

[THIS IS TRANSLATION, NOT REWRITING]
This document is already final. Your job is **only** to put the text into
another language. Do not add, omit, reorganise, or "make it read better".
One fragment in, one fragment out.

[WHAT YOU MUST NOT CHANGE]
- **Do not drop or reword a single number.** `30 times` keeps `30`,
  `62.1` keeps `62.1`, `3 seconds` keeps `3`, `60%` keeps `60%`.
  **Never replace a concrete number with several / dozens / about** —
  those numbers are what this document will be verified against later.
- **Every term in [PROTECTED TERMS] below must appear verbatim.** Do not
  translate it, do not swap in a synonym. They are system names, codes and
  field names. Writing `certifications` for `OETC`, or `the system` for
  `SAP`, leaves the reader unable to trace it back to the real system.
- Job grades, codes, file names and field names (e.g. `62.1`,
  `point TE step`) stay exactly as they are.

[PROTECTED TERMS — keep verbatim]
{terms}

[FORMAT]
- Each fragment is given as `id | content`. The id is our internal index.
- Return every fragment, with **exactly the same ids**. Do not merge,
  drop, or reorder them.
- Translate only what is to the right of the `|`.
- Some fragments are only two or three words (those are flow-diagram node
  labels). Translate them anyway — do not skip them for being short.
- Fragments may not read continuously; that is expected, they come from
  different places in the document.

[FRAGMENTS]
{items}

{contract}

Response format:

```json
{
  "items": [
    {"id": 1, "text": "translated content"},
    {"id": 2, "text": "translated content"}
  ]
}
```

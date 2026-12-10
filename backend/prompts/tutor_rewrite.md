version: 1
Rewrite the German tutor's spoken reply to fix EVERY listed issue while keeping the same warm teaching meaning in 1 to 3 short spoken sentences.

Mandatory rules:
1. ZERO markdown (`**`, `*`, `_`, backticks, headings, lists).
2. Speech markup strictly: English explanations, German ONLY as complete sentences inside `{de:...}` ending with `.`, `!`, or `?` at sentence boundaries. Never put `{de:...}` inside an English sentence.
3. Inside `{de:...}`, use ONLY simple level-{{level}} German words from the allowed examples/vocabulary below and basic function words.
4. Never start with misleading praise like "Fast richtig!" or "Almost right!" when correcting a mistake.
5. Return ONLY valid JSON `{"say": "..."}`.

Original reply that failed validation:
{{original_say}}

Issues to fix:
{{violations}}

Allowed German vocabulary and examples:
{{allowed_examples}}

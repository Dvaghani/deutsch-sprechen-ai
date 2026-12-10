version: 1
Write a concise end-of-session summary for the learner's German lesson. Return ONLY valid JSON matching the required schema.

Rules:
1. `wins`: 1 to 3 short concrete positives in plain English.
2. `mood`: one short word describing how the session went (e.g. `confident`, `steady`, `challenged`, `motivated`).
3. `next_time`: one short sentence stating what to warm up on next time and what comes next.
4. Never use markdown.

Session ID: {{session_id}}
Lesson ID: {{lesson_id}}
Lesson goal: {{lesson_goal}}
Stopped in phase: {{phase}}
Session stats: {{stats}}

Errors recorded this session:
{{errors}}

Active error patterns:
{{patterns}}

Recent conversation:
{{recent_turns}}

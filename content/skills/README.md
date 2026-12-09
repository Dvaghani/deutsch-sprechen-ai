# Skill items

One file per curriculum item: `content/skills/<skill_id>.yaml`. The file name (without
`.yaml`) must equal the `skill_id` inside. To add an item, copy
`grammar.articles.nominative.yaml` (or `grammar.accusative.articles.yaml` if it has
prerequisites), rename it and edit it.

| Field | Meaning |
| --- | --- |
| `skill_id` | Dotted id, letters, digits, `.`, `_`, `:` and `-` only, e.g. `grammar.dative.articles`. |
| `kind` | `grammar`, `vocabulary`, `sound` or `chunk`. |
| `level` | `A1`, `A2`, `B1` or `B2`. |
| `order` | Whole number, 0 or more: where the item sits in the curriculum. Unique across all items; leave gaps (10, 20, 30) so you can insert items later. |
| `title` | Short English name. |
| `rule_en` | The rule in plain English. Lessons and feedback explanations are generated from this text, so it must be correct and complete. |
| `examples` | 3 to 5 items, each `de` (German sentence), `en` (translation) and `highlight` (the words in `de` the example is about). |
| `prerequisites` | List of `skill_id`s to learn first (may be empty). |
| `topic` | Optional. The Goethe A1 theme the item belongs to, e.g. `Familie` or `Essen und Trinken`. |
| `vocab` | Optional list of `de`, `en` and optional `picture` (a picture id, see below). A `vocabulary` item needs at least 10 entries. |
| `common_errors` | Optional. Typical learner mistakes as `wrong`, `right` and `note_en` (why it is wrong). Used by the mistake engine and for wrong answers in drills. |

What `make content-check` enforces:

- the file name equals `skill_id`; `skill_id` and `order` are unique;
- every highlight word occurs as a whole word in its `de` sentence (case and punctuation ignored);
- every prerequisite exists, has no cycle, and is not of a higher level than the item;
- there are 3 to 5 examples, and in each common error `wrong` differs from `right`;
- a `vocabulary` item has at least 10 `vocab` entries, and a noun is written with its article (`der Hund`). The check is simple: a vocabulary entry that is a single capitalised word (`Hund`) is an error; multi-word entries and lower-case words pass;
- every `picture` id exists in `content/pictures/manifest.json` (otherwise run `make pictures-manifest`, or pick another id; look ids up with `grep` in that file);
- unknown fields are errors (a typo in a field name is reported, not ignored).

Pictures are Fluent Emoji (MIT). An id is the snake_case folder name ("Red apple" is `red_apple`). `make pictures` downloads the ones the content uses.

An item with no lesson yet gives a warning, not an error. Run `make content-check` after every
edit; it lists all problems with the file and field.

# Person files

One directory per person holds everything personal. The skill package itself never contains a person's name, terms, or quotes.

- `profile.md`: how they deliver information, as rules a decoder can follow, each with its evidence.
- `glossary.json`: what their terms mean.
- `corrections.jsonl`: decodes that turned out wrong.

These files quote private conversations. Keep them in `~/.config/agents/people/<first>-<last>/`, or in a `<first>-<last>-communication` skill in the owner's own unshared personal skills when the owner chooses that. Never put them in a project checkout, a shared or public repository, or this skill's own folder. Ask the owner before you create, copy, or publish them.

## Glossary entries

`glossary.json` is a list of objects:

- `term`: the word as they say it.
- `meaning`: one or two plain sentences. Leave it out when the status is `unknown`.
- `status`: `confirmed` (the person approved the meaning), `documented` (a written team source defines it), `draft` (inferred from use), or `unknown` (they use it, and nobody has said what it means).
- `source`: the document path for `documented`; who and when for `confirmed`.
- `aliases`: other spellings, including how transcripts mishear it.
- `match`: optional exact phrases to look for, used instead of `term` and `aliases` when the bare word is too common, such as "on the shelf" for "shelf".
- `clash`: optional. How listeners usually understand the word, when that differs.
- `example`: a real quote that shows the use.

## Record a correction

1. Resolve where the files are, following symlinks. If that is inside a project checkout, a shared repository, or an installed skill's cache, do not write there. For a personal skill, edit its source repository, and push only with the owner's approval. Otherwise ask the owner for a private location.
2. Show the owner the line and append it once they agree. A request to record the correction is agreement. The line goes in `corrections.jsonl`, numbered in order: `{"item_id": "C001", "at": "<date>", "before": [{"author": "", "text": ""}], "said": "<their words>", "decoded": "<what the decode claimed>", "gold": {"kind": "action|answer|decision|information|aloud", "next_action": "", "owner": "", "by_when": ""}, "confirmed_by": "<name>"}`.
3. Only the person, or the listener who acted on it, can confirm a correction. Leave `confirmed_by` empty when nobody has.
4. If a term caused the error, propose the new glossary wording to the owner and change the entry after they agree. It becomes `confirmed` only when the meaning came from the person; the owner's own guess stays `draft`.
5. Change `profile.md` only when at least three confirmed corrections show the same pattern, and the owner agrees.

## Set up a new person

1. Get the person's agreement to have their messages and meetings studied.
2. Write a glossary from their own usage: terms they use far more than others in the same conversations, terms that made a listener ask "what do you mean", and terms whose documented meaning differs from their use.
3. Compare their delivery with other people in the same conversations before writing a profile rule. A habit everyone shares is not a profile rule.
4. Ask the person to review the glossary. Until then nothing is `confirmed`.

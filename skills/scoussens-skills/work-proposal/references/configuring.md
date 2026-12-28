# Learn the place, then set it up

The skill holds no rate, client, currency, or folder of its own. Everything
that belongs to one place is found there and, with the user's yes, recorded
there. A place is the repository or folder the proposal is for.

## What to discover

Look before asking, and take the first source that answers. A setting that is
already saved wins over a search.

| Setting | Where to look |
| --- | --- |
| `agreements` | Files that mention rates, terms, or a statement of work; earlier proposals; a contract or billing system the session can read |
| `actuals` | A time log, tracker entries with hours, or invoices for comparable work |
| `pricing.unit` and `pricing.currency` | The agreement first, then the newest earlier proposal |
| `template` | A template or an accepted proposal in the place's documents folder |
| `drafts` | The folder that holds earlier proposals |
| `paper` | Earlier PDFs, or the country the readers are in |

Also learn what no setting holds, because it changes with each proposal: who
reads this one, which work it covers, where that work lives, and which design
system it has.

Take a candidate from this search as a suggestion. An old proposal shows what
was quoted once, not what is agreed. When two sources disagree on a rate or a
term, show both and ask.

## What to create, and where

| What | Where it goes | When |
| --- | --- | --- |
| The draft, its cover email, and any technical document | The `drafts` folder, or the reply when there is none | Each proposal |
| The `proposal` settings | The place's `.nthplusio-skills/config.json`, or the user's personal settings file | Once, after the user's yes |
| A template of its own | A file in the place, named by `template` | Only when the user wants sections or wording that differ from the skill's |

Never write into the installed skill folder. It is the same for every place,
and an update replaces it.

## Save the settings

Draft first with what you found. Then offer once to save it, so the next
proposal starts there. Load `configuring-skills` if it is available. Otherwise
show the exact change to the file and write it after the user's yes:

```json
{
  "schema_version": 1,
  "sections": {
    "proposal": {
      "agreements": ["<folder, file, or system>"],
      "pricing": {"unit": "<hours, days, fixed, or none>", "currency": "<code or symbol>"},
      "drafts": "<folder>"
    }
  }
}
```

Keep any other sections in the file as they are. Save where a rate is kept, not
the rate: the repository file is shared with everyone who can read the
repository. Offer the personal file when the repository is public or when the
location itself is private. Leave out client names, prices, and terms from both.

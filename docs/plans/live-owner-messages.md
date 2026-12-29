# The lead's own messages come from the live conversation

## Problem

The recorder reads the lead's conversation itself on Amp and on Claude Code. An adapter can also hand it a saved file, named in `ORCHESTRATE_OBSERVATIONS`. The checks on that file asked only whether it named Amp. These cases were reproduced through the real commands in a Claude Code lead:

- An approval the owner had rewound counted again when a saved file held it.
- An approval nobody typed was accepted from a saved file.
- A saved file lifted the launch limit without a launch card.
- A saved file labeled an ordinary message as the release of a pause, and the pause ended.

The same file under another host's name would have bypassed the checks in an Amp lead too.

Separately, an owner who had answered a card in words could not confirm the answer on Claude Code. The refusal told them to show the output of `amp-confirm`, which ran only on Amp.

## Design

`intake.lead_host` says which host's own record of the lead conversation this command can read, from the session that runs it. When there is one, `intake.adapter` takes the lead's messages from it, whatever host the file names. The file can still add messages from other conversations, but no owner approval, revocation, cancellation or launch limit. It can still label a lead message, for example as a correction, but not as a pause or a release.

A file that names Amp or Claude Code is refused when the command does not run in the lead's own conversation there.

`intake.py confirm` replaces `amp-confirm` and works on both hosts.

## Acceptance criteria

- [x] On both hosts, a saved file cannot supply an approval or restore a withdrawn one, whatever host it names.
- [x] On both hosts, a saved label cannot turn a lead message into the release of a pause.
- [x] On both hosts, a saved file cannot change the launch limit.
- [x] On both hosts, a saved file can still supply a design ruling from another conversation.
- [x] An earlier answer given in words can be confirmed on Claude Code.

## How to verify

`npm run verify`. `SavedFile` in `test_intake.py` holds the shared tests. `AmpSavedFile` and `ClaudeSavedFile` run them on each host. A new host adds one class.

## Decisions

The owner agreed to all of these on 28 December 2026.

| Decision | Alternative rejected |
| --- | --- |
| Always read the lead's messages live when the recorder can | Trust the file's host name, which the file itself supplies |
| One `confirm` command for both hosts | Ask the question again under a new number |
| No separate adapter module, and saved names such as `ampStamp` stay | Move all host code. Both hosts already share the card reader, and most remaining checks cover Amp's slow export or its older receipts. Renaming saved fields would mean migrating existing runs |

## Out of scope

A saved file can still supply a pause or a release from a conversation other than the lead's, as it could before.

## Effect on existing runs

An approval or launch limit that exists only in a saved file stops counting in a lead whose conversation the recorder can read. The owner types it again. In such a lead, messages from other conversations are recorded under the lead's host. A link recorded under another host's name has to be made again.

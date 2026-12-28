# When structure earns its cost

Every step below costs more to build and keep correct than the one above it. Recommend the first step that answers the owner's question, and say why the step above falls short. "Table" here means whatever this codebase stores records in.

| Step | Good for | Not enough when |
| --- | --- | --- |
| 1. One ID, and references to it | Two places that mean the same thing | An outside system will not hold your ID |
| 2. A mapping table | Outside systems with their own IDs | You need to know what happened, not only what is the same |
| 3. An events or links table (`from`, `to`, `kind`, `at`, `source`) | "What changed before this broke?" across a few kinds of event | Questions follow chains of unknown length across many kinds |
| 4. One shared model of things and relations, kept in code | Several programs or teams that must agree on the vocabulary | One program and one schema already hold it |
| 5. A graph store or graph queries | Regular questions over chains that relational queries answer badly | Always try 3 first |

## The test for a graph

Recommend a graph trial only when the evidence answers yes to all five. Put the evidence in the record.

1. **A real question.** Someone asks it regularly now. Quote where: a ticket, a runbook, an incident note or the owner's request.
2. **A long chain.** Answering it crosses three or more relations, or a number of hops nobody knows in advance.
3. **Several sources.** The chain crosses three or more systems that each keep their own record.
4. **Solid identity.** The things in the chain already have one ID each. A graph over mismatched names links the wrong things faster.
5. **Joins tried.** A links table or a recursive query was tried, or you can show from the schema and the data size why it would fail.

Then name the owner who will keep the graph current. A stale graph gives wrong answers with confidence.

Four yes answers mean no graph yet. Report the missing one as the thing to fix.

## Shape of a trial

Keep it beside the existing stores and rebuild it from them, so it can be deleted. Load only the things and relations the one question needs. Compare its answers with five past cases whose cause is known. Agree in advance what result ends the trial.

Formal standards for shared vocabularies, such as RDF, OWL and SHACL, pay off when several teams or outside parties must exchange the same definitions. For one codebase, types and constraints in its own language do that job.

## Correlating events

Suggest a scoring rule only after step 3 is in place. Then:

- Run it on incidents with a known cause before anyone relies on it. A rule whose time window excludes the cause of a known incident is wrong, however good the formula looks.
- Show each suggestion with the events behind it, and call it a suggestion.
- Closeness in time ranks suspects. It proves nothing.

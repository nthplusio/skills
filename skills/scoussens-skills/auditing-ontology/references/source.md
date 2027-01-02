# Where these checks come from

The starting point is a Netflix Technology Blog article, [Ontology-Driven Observability: Building an End-to-End Knowledge Graph at Netflix Scale](https://netflixtechblog.com/ontology-driven-observability-building-an-end-to-end-knowledge-graph-at-netflix-scale-421392cf5adf) (October 16, 2026). This skill describes its ideas in its own words and adapts them to smaller codebases.

## What the article argues

Investigations are slow because each tool names the same service differently, so nobody can join what the tools know. The team built one shared model of services, alerts, changes, incidents and chat, fills it from each tool, links events that probably caused each other, and lets specialist agents propose causes for people to approve.

## What it does not show

The article reports no measured result: no change in time to find a cause, and no accuracy for its proposed causes. Its authors say that the proposed causes are sometimes wrong. Its sample chain of linked events also includes a gap longer than the time window it describes. Treat it as a well-argued design from one very large company, not as proof that the design pays off, least of all at a smaller size.

## What carries over

| Idea | Why it holds at any size |
| --- | --- |
| Settle identity first | Two systems are enough to disagree about a name |
| Check names against an authority on arrival | It costs one lookup |
| Use certain methods before a model | Cheaper, and wrong less often |
| Constrain model answers with types | One bad row is enough to mislead the next reader |
| Extras never block the main work | Every outside service has a bad day |
| Suggestions carry their evidence | A reader needs to know what to trust |
| Record the reasoning in an incident | People forget, and people leave |
| A person approves changes based on a guess | The guess is sometimes wrong |

## What was left out

- **A graph store and formal ontology languages.** They answer a coordination problem between many teams and tools. [When structure earns its cost](structure.md) gives the test for needing them.
- **Many specialist agents.** Those need clean links to work from. Fix the links first.
- **Automatic repair.** The article lists it as future work.
- **Fixed scoring weights.** Weights from another company's incidents say nothing about yours.

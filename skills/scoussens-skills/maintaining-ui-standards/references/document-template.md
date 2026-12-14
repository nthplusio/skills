# Starting a UI standards document

Use this only when the product has no standards document. Fill a section only with rules the code already states or the owner has approved; leave a section out rather than inventing rules for it. Write each rule as one plain sentence that names the component that carries it, then say how it is enforced.

```markdown
# <Product> UI standards

Read this before building or changing a page, component or layout. It lists the components to use and the rules every page follows. The rules a pattern can catch are enforced by <lint config path>.

## Theme

<Where the tokens live, how light and dark are chosen, and what each colour role means. Point to the token file; do not copy values.>

## Components

- **<Component>** <is the one way to do its job>. <When to use it, and what not to build by hand instead.>

## Layout

1. **<Rule as a short claim.>** <One or two sentences, naming the component that carries it.>

## Where actions go

<Page, card, row and dialog actions, and where destructive actions sit.>

## Enforcement

| Rule | How it is enforced |
| --- | --- |
| <rule> | <lint rule id, shared component, or review> |
```

Point `AGENTS.md` (or the repository's agent guidance) at the new file so agents read it before UI work, and record its path with `configuring-skills`.

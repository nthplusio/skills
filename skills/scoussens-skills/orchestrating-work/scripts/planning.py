"""The outcome breakdown in plan.json: what the rest of the goal needs, tied to the criteria it serves.

Each entry of plan.outcomes is one outcome, numbered O1, O2, ... in order. Its `tasks` are the plan's tasks that
deliver it, ordered by their own dependsOn; its `after` names what its design waits on while it has no tasks yet.
From these and the run's state, `evaluate` says where each outcome stands (done, current, upcoming or remaining),
what blocks it, and what the lead must plan now. run.py reads it; nothing here writes."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from graphlib import CycleError, TopologicalSorter

import coordination

DECISION = re.compile(r"D[1-9][0-9]*")
PROGRESS = "task:"  # prefix of a task's progress in the decision review's inputs
PLAN_IT = ("Design it now, while workers run: split it into tasks in plan.json, order them with dependsOn, list them "
           "in its tasks and sync. If its design truly waits on a decision or a task, name that in its after.")


def items(plan):
    return [{"id": f"O{i}", **item} for i, item in enumerate(plan.get("outcomes", []), 1)]


def effective_seats(plan, settings, lifecycle, run, warnings):
    """Count live assignments first. A plan supplies only the tasks they don't cover. The last value says whether the
    model is already committed: that work is reserved, running or finished with no retry due."""
    live = defaultdict(list)
    if run:
        allocation = run.allocation
        for name, attempt in allocation.active.values():
            live[name].append({**attempt.get("reservation", {}), "model": attempt["model"]})
        for name, slot in allocation.pending.values():
            live[name].append(slot.get("assignment", slot))
    planned = {task["name"]: task for task in plan["tasks"]}
    for name in dict.fromkeys([*planned, *live]):
        task = planned.get(name, {})
        row = run.rows.get(name) if run else None
        if name in live:
            for bound in live[name]:
                model = bound.get("model")
                if not model and row["reserved"] and not settings.get("seatPlan"):
                    # Legacy reservations omit the model. Replay the synced offer, before any edits.
                    terms = row.get("offer", {"model": row["model"]})
                    model = terms["model"] if row["status"] == "pending" else run.suggested_model(row, terms) or row["model"]
                if not model:
                    model = run.launch_model(row) if task else row["model"]
                yield name, bound.get("type", row["type"]), model, bound.get("seatReason", task.get("seatReason")), True
            continue
        model = lifecycle.resolve_seat(task, settings)["model"]
        role, committed = task["type"], False
        if row and row["status"] not in ("pending", "pruned"):
            role = row["type"]
            retry = run.retry_reason(row) and not run.superseded(name) and row["attempts"] < run.limit(row)
            if not retry and row["status"] != "running" and "@" not in row["model"]:
                warnings.append(f"{name}: finished attempt {row['attempts']} on {row['model']} recorded no effort; "
                                "excluded from seat ranking and the worker count")
                continue
            committed = not run.retry_reason(row) or run.superseded(name)  # An exhausted task can still be reassessed.
            if role != "verifier":
                if not retry:
                    model = row["model"]
                elif model:
                    model = run.launch_model(row)
        yield name, role, model, task.get("seatReason", ""), committed


def check_seats(plan, settings, lifecycle, run=None):
    """Use the same population for the worker total and for the seats above the lead. The third value says whether
    work already committed breaks the limit alone, so lowering seats cannot clear it."""
    errors, warnings = [], []
    if not settings.get("seatPlan") and not any(task.get("seat") for task in plan["tasks"]):
        return errors, warnings, False  # Legacy model-only runs have no seat contract.
    models_of = __import__("models")
    group = "backup_seats" if lifecycle.model_profile(settings) == "backup" else "seats"
    named = [lifecycle.RENAMED_SEATS.get(task.get("seat"), task.get("seat")) for task in plan["tasks"]]
    used = {"lead", "general", "step_up"} | {lifecycle.SEATS.get(seat, (seat,))[0] for seat in named}
    reasons = {}
    for name, faults in settings.get("models", {}).get("faults", {}).items():
        for key, why in faults.items():  # The other profile's faults matter once a usage limit switches to it.
            reasons.setdefault((name == group and key in used, why), []).append(f"{name}.{key}")
    for (needed, why), keys in reasons.items():
        (errors if needed else warnings).append(f"{', '.join(keys)}: {why}")
    if errors:
        return errors, warnings, False
    ranks = {}
    for tier, models in enumerate(settings.get("model_ranks", [])):
        if not models or not all(models):
            return ["model_ranks needs a nonempty list of model IDs at each rank"], warnings, False
        for model in models:
            if model in ranks:
                return [f"model_ranks lists {model} twice; give each model one rank"], warnings, False
            ranks[model] = tier

    def rank(value):
        return models_of.strength(value, ranks)

    seats = {**settings["seats"], **lifecycle.active_seats(settings)}
    lead = plan.get("leadModel", seats["lead"])
    reasons = {description.casefold(): None for _, description in lifecycle.SEATS.values()}
    workers = fixed = 0
    above = []
    try:
        lead_rank, standard = rank(lead), rank(seats["general"])
        for name, role, model, reason, committed in effective_seats(plan, settings, lifecycle, run, warnings):
            workers += role == "worker"
            if not model:  # No backup mapping: the task cannot launch on this profile.
                continue
            actual = rank(model)
            chosen = role == "verifier" and (plan.get("setup") or {}).get("checker") == "different"
            if actual > lead_rank and not chosen:  # The owner picked this checker, however strong.
                warnings.append(f"{name}: {model} ranks above the lead {lead}")
                if role == "worker":
                    above.append(name)
                    fixed += committed
            if actual > standard and reason is not None:  # Older launches stored no reason outside the plan.
                reason = " ".join(reason.casefold().split())
                if not reason or reasons.get(reason, name) != name:
                    errors.append(f"{name}: give a task-specific seatReason for escalation above {seats['general']}")
                reasons[reason] = name
    except (ValueError, lifecycle.LifecycleError) as err:
        return [str(err)], warnings, False
    stuck = fixed * 2 > workers and not errors
    if len(above) * 2 > workers:
        errors.append(f"{len(above)} of {workers} worker tasks rank above the lead {lead}: {', '.join(above)}; "
                      + ("lowering seats cannot clear this, because enough of that work is reserved, running or finished"
                         if stuck else "lower their seats for future attempts or raise the lead, then sync"))
    return errors, warnings, stuck


def self_checked(plan, settings, lifecycle, covers, run=None):
    """Suggest another model for each file-changing task whose every check runs on the model that wrote it. Silent when
    no configured model is as strong, or the owner chose the saved checker: a separate agent is enough then."""
    setup = plan.get("setup") or {}
    if not any(task.get("seat") for task in plan["tasks"]) or setup.get("checker") == "saved":
        return []
    models_of = __import__("models")
    primary = lifecycle.model_profile(settings) == "primary"
    seats = {key: model for key, model in lifecycle.active_seats(settings).items()
             if not models_of.fault(settings, key, "seats" if primary else "backup_seats")}
    allowed = {key: model for key, model in seats.items() if key in ("verifier", "general", "judgment")}
    models = {name: model.partition("@")[0]
              for name, _, model, *_ in effective_seats(plan, settings, lifecycle, run, []) if model}
    live = [task for task in plan["tasks"] if not task.get("supersededBy") and task["name"] in models]
    warnings = []
    for task in live:
        name = task["name"]
        if task["type"] == "verifier" or not task.get("pathsAllowed"):
            continue
        checks = [t["name"] for t in live if t["type"] == "verifier"
                  and (t["verifies"] == name if "verifies" in t else name in covers(t))]
        if checks and all(models[check] == models[name] for check in checks):
            said = f"{name}: {models[name]} wrote it and runs every check of it ({', '.join(checks)}); consider "
            if key := models_of.other_model(settings, allowed, {models[name]}):
                warnings.append(f"{said}a verifier of it on the {key} seat, {allowed[key]}")
            elif primary and (key := models_of.other_model(settings, seats, {models[name]})):
                warnings.append(f"{said}{seats[key]}, by asking the owner setup question S5")
    return warnings


def assign_keys(meta, plan):
    """Bind labels at sync, never at read time. Match only exact, unique subjects across edits."""
    prior = meta.get("planKeys", {})
    if prior.get("revision") == meta["planDigest"]:
        return
    revision = meta["planDigest"]
    keys = {"revision": revision, "labels": {}, "subjects": {}, "references": {}, "ambiguous": []}
    for prefix, subjects in (("A", plan.get("decisionAreas", [])), ("O", [i["outcome"] for i in items(plan)])):
        previous = {}
        for key, text in prior.get("subjects", {}).items():
            if key.startswith(prefix):
                previous.setdefault(text, []).append(key)
        counts = Counter(subjects)
        for index, text in enumerate(subjects, 1):
            label = f"{prefix}{index}"
            matches = previous.get(text, [])
            if counts[text] == 1 and len(matches) == 1:
                key = matches[0]
            else:
                seed = [meta["runId"], meta["startedAt"], meta["revision"], revision, label]
                key = prefix + "-" + hashlib.sha256(json.dumps(seed).encode()).hexdigest()[:20]
                if counts[text] > 1 or len(matches) > 1:
                    keys["ambiguous"].append(label)
            keys["labels"][label] = key
            keys["subjects"][key] = text
    reopen = set(keys["ambiguous"])
    for item in items(plan):
        keys["references"][keys["labels"][item["id"]]] = [keys["labels"].get(ref, ref) for ref in item["criteria"]]
        if item["id"] in reopen:
            reopen.update(item["criteria"])
    if not prior:
        keys["original"] = {"revision": revision, "labels": dict(keys["labels"]), "references": keys["references"]}
        review = meta.get("decisionReview")
        if review and "coverage" in review:
            review["coverage"] = {keys["labels"].get(k, k): v for k, v in review["coverage"].items()
                                  if k not in reopen and (not k.startswith("A") or k in keys["labels"])}
    else:
        keys["original"] = prior["original"]
    meta["planKeys"] = keys


def check(plan, active_ids=None):
    """The errors in plan.outcomes, for check_plan. Task names are checked against plan.tasks, decision IDs only
    for their form: the ledger is read when the run is."""
    names = {t["name"] for t in plan["tasks"]}
    known = {f"A{i}" for i, _ in enumerate(plan.get("decisionAreas", []), 1)}
    if active_ids is None:
        active_ids = {f"R{i}" for i, _ in enumerate(plan.get("acceptanceCriteria", []), 1)}
    known.update(active_ids)
    errors = []
    for index, item in enumerate(plan.get("outcomes", []), 1):
        ident = f"plan.outcomes O{index}"
        for ref in item["criteria"]:
            if ref not in known:
                errors.append(f"{ident}: {ref} is not active; use a current criterion or decision area from "
                              f"{', '.join(sorted(known)) or 'the amended plan'}")
        for key in ("tasks", "after"):
            for ref in item.get(key, []):
                if ref not in names and not (key == "after" and DECISION.fullmatch(ref)):
                    what = "a task" if key == "tasks" else "a task or a decision ID such as D7"
                    errors.append(f"{ident}: {key} names {ref}, which is not {what}")
        if item.get("tasks") and item.get("after"):
            errors.append(f"{ident}: order planned tasks with their dependsOn; after is for an outcome not yet "
                          "broken into tasks")
    return errors


def decision_ids(plan):
    return {ref for item in items(plan) for ref in item.get("after", []) if DECISION.fullmatch(ref)}


def progress(run, digest):
    """Track results separately from integration, including partial results and each replacement's handoff."""
    names = {name for item in items(run.plan) for name in item.get("tasks", []) + item.get("after", [])
             if name in run.tasks}
    if run.settings.get("seatPlan"):
        names.update(name for name, task in run.tasks.items() if task["type"] != "verifier")
    result = {}
    for name in sorted(names):
        if coordination.is_monitor(run.tasks[name]):
            continue
        evidence = []
        for leaf in run.leaves(name):
            row = run.rows[leaf]
            if row["finishedAt"]:
                evidence.append((leaf, row["finishedAt"], row["handoffPath"], row["verification"],
                                 run.cleared(leaf), row["integration"]))
        result[PROGRESS + name] = digest(evidence) if evidence else "open"
    return result


def descendants(edges, roots, stop=()):
    """Everything the roots reach. A node in stop is reached but passes nothing on, unless it is a root."""
    found = set(roots)
    todo = list(found)
    while todo:
        at = todo.pop()
        if at in stop and at not in roots:
            continue
        for child in edges.get(at, []):
            if child not in found:
                found.add(child)
                todo.append(child)
    return found


def prerequisites(run, entries):
    ledger = {e["id"]: e for e in (run.ledger or {}).get("entries", [])}
    parents = {key: entry["after"] for key, entry in ledger.items()}
    ids = descendants(parents, [e["id"] for e in entries])
    missing = ids - ledger.keys()
    if missing:
        raise ValueError("Missing decision prerequisites: " + ", ".join(sorted(missing)))
    try:
        TopologicalSorter({key: parents[key] for key in sorted(ids)}).prepare()
    except CycleError as err:
        raise ValueError("Decision cycle: " + " -> ".join(err.args[1])) from err
    return [e for key, e in ledger.items() if key in ids]


def settled(run, quality):
    """Tasks that passed and are integrated, and recorded checks. Neither can hide that a reworded criterion is unproven."""
    done = {PROGRESS + name for name in run.tasks if (leaves := run.leaves(name)) and all(map(run.cleared, leaves))}
    return done | {check["id"] for check in quality.get("checks", [])}


def routine(key, before, after, moved, additions):
    """Whether a change only records work as it happens, so the next review saves it without a written reason."""
    kind, _, name = key.partition(":")
    if after is None or after == "missing":
        return False
    if kind == "result":  # a handoff edited in place, with no progress to explain it, still needs a reason
        return before is None or PROGRESS + name in moved
    return key.startswith(PROGRESS) or key in additions or (kind in ("work", "finding") and before is None)


def review(run, entries, areas, labels, proposals, directives, digest):
    """Compare exact inputs, following both old and current links so removing a link cannot hide its impact.
    A change marked routine reopens the areas it bears on but needs no reason and holds no card or task."""
    prior = run.meta.get("decisionReview", {})
    quality = run.quality or {}
    amendments = quality.get("amendments", [])
    goal = digest([run.plan, directives, amendments])
    edges = defaultdict(set)
    inputs = {"plan": digest(run.plan), "goal": digest(run.plan["goal"])}
    scoped = {e["id"] for e in entries}
    for entry in prerequisites(run, entries):
        key = entry["id"]
        fields = {k: v for k, v in entry.items() if k not in ("shown", "consequences", "reading")}
        if vetoed := entry.get("reading", {}).get("vetoed"):  # showing a reading changes nothing to review
            fields["vetoed"] = len(vetoed)
        inputs[key] = digest(fields)
        for parent in entry["after"]:
            edges[parent].add(key)
        if entry.get("supersededBy"):
            edges[key].add(entry["supersededBy"]["by"])
        for block in entry["blocks"]:
            if run.prefix and block.startswith(run.prefix):
                edges[key].add(PROGRESS + block[len(run.prefix):])
        for criterion in (entry.get("determination") or {}).get("criteria", []):
            edges[criterion].add(key)
    edges["goal"].update(scoped)
    for label, text in areas.items():
        key = labels.get(label, label)
        inputs[key] = digest(text)
        edges["goal"].add(key)
    for route in run.plan.get("decisionRoutes", []):
        key = "topic:" + route["topic"]
        inputs[key] = digest(route)
        for parent in route["after"]:
            edges[parent].add(key)
    for item in items(run.plan):
        key = labels.get(item["id"], item["id"])
        refs = [labels.get(ref, ref) for ref in item["criteria"]]
        inputs[key] = digest({**item, "id": key, "criteria": refs})
        edges[key].update(refs)
        for name in item.get("tasks", []) + item.get("after", []):
            edges[name if DECISION.fullmatch(name) else PROGRESS + name].add(key)
        for ref in refs:
            edges[ref].update(PROGRESS + name for name in item.get("tasks", []))
    for name, task in run.tasks.items():
        inputs["work:" + name] = digest(task)
        edges["work:" + name].add(PROGRESS + name)
        for parent in task.get("dependsOn", []) + ([task["verifies"]] if task.get("verifies") else []):
            edges[PROGRESS + parent].add(PROGRESS + name)
        for leaf in run.leaves(name):
            if leaf != name:
                edges[PROGRESS + leaf].add(PROGRESS + name)
    for key, brief in quality.get("briefs", {}).items():
        for decision in brief.get("decisions", []):
            edges[decision].add(PROGRESS + key)
    for criterion in quality.get("criteria", []):
        if criterion["scope"] != "run":
            edges[criterion["id"]].add(PROGRESS + criterion["scope"])
    for check in quality.get("checks", []):
        for parent in [*check["criteria"], *check["dependsOn"], *check["rulings"],
                       *(PROGRESS + name for name in check["attempts"])]:
            edges[parent].add(check["id"])
    for item in amendments:
        key = "amendment:" + item["id"]
        inputs[key] = digest(item)
        edges[key].add(item["criterion"])
        if item.get("decision"):
            edges[item["decision"]].add(item["criterion"])
    goal_record = getattr(run, "goal", {})
    for ident, request in getattr(run, "lead", {}).get("intake", {}).items():
        if request["goal"] != goal_record.get("id") or request["run"] != run.workspace.name:
            continue
        route = goal_record.get("routes", {}).get(ident, {})
        if request.get("direct") and route.get("disposition") != "attach":
            continue
        key = "request:" + ident
        inputs[key] = digest([request, route.get("id")])
        if route.get("disposition") == "attach":
            edges[key].add(PROGRESS + route["link"])
    # A changed run-wide criterion makes its own evidence stale, so the goal stays unaccepted until a new check passes.
    run_wide = {c["id"] for c in quality.get("criteria", []) if c["scope"] == "run"}
    rewords = defaultdict(set, {key: {key} for key in run_wide})
    for item in amendments:
        if item["criterion"] in run_wide:
            rewords["amendment:" + item["id"]].add(item["criterion"])
            if item.get("decision"):
                rewords[item["decision"]].add(item["criterion"])
    originals = {e["id"]: e for e in goal_record.get("directives", []) if e.get("observation")}
    links, unresolved = {}, []
    for event in directives:
        if not isinstance(event, list):  # pre-observation instruction, already part of the goal digest
            continue
        ident, _, link = event
        key = "directive:" + ident
        inputs[key] = digest([event, originals[ident]["observation"]["digest"]])
        links[ident] = link
        if link.get("kind") != "verify":
            unresolved.append(ident)
            edges[key].add("goal")
        else:
            edges[key].add(link["criterion"])
            if link.get("amendment"):
                edges[key].add("amendment:" + link["amendment"])
                rewords[key].update(rewords["amendment:" + link["amendment"]])
    results = progress(run, digest)
    inputs.update(results)
    research = {v["detail"] for v in prior.get("coverage", {}).values() if v["kind"] == "research"}
    for name, row in run.rows.items():
        key = "result:" + name
        if not row["handoffPath"] or (PROGRESS + name not in results and name not in proposals and name not in research
                                      and key not in prior.get("inputs", {})):
            continue
        path = run.workspace / row["handoffPath"]
        inputs[key] = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "missing"
        edges[key].add(PROGRESS + name)
    for name, proposed in proposals.items():  # a support task's whole handoff, or one decision a handoff proposes
        inputs["proposal:" + name] = digest([proposed, inputs["result:" + name]] if isinstance(proposed, str) else proposed)
    for key, finding in quality.get("findings", {}).items():
        inputs["finding:" + key] = digest(finding["report"])
        edges["finding:" + key].update(finding["report"]["criteria"])
    handoffs = {name: path for name, path in proposals.items() if isinstance(path, str)}
    snapshot = {"goal": goal, "inputs": inputs, "proposals": handoffs, "links": links,
                "edges": {k: sorted(v) for k, v in edges.items()}}
    for source, targets in prior.get("edges", {}).items():
        edges[source].update(targets)
    for key, basis in prior.get("coverage", {}).items():
        detail = basis["detail"]
        if basis["kind"] == "decision":
            edges[detail].add(key)
            edges[key].add(detail)
        elif basis["kind"] == "conditional":
            edges["topic:" + detail].add(key)
        elif basis["kind"] == "research":
            edges[PROGRESS + detail].add(key)
    old = prior.get("inputs", {})
    changed = {key for key in inputs.keys() | old.keys() if inputs.get(key) != old.get(key)}
    if "edges" not in prior:
        # An unchanged pre-upgrade review is historical evidence, not a review of newly changed inputs.
        if prior and prior["goal"] == goal:
            changed = {k for k in changed if k in old or DECISION.fullmatch(k) or k.startswith(PROGRESS)}
        elif not prior and not (scoped or areas or amendments or directives or proposals or run.settings.get("seatPlan")):
            changed = {k for k in changed if k.startswith(PROGRESS) and inputs[k] != "open"}
    if prior and prior["goal"] != goal and not changed:
        changed.add("plan")
    changes, affected = [], set()
    area_keys = {labels.get(label, label) for label in areas}
    moved = {key for key in changed if key.startswith(PROGRESS)}
    additions = {"amendment:" + a["id"] for a in amendments if a["action"] == "add" and not a.get("decision")} - old.keys()
    # Work bears on a run-wide criterion without changing the other work under it. Only what redefines the
    # criterion spreads further: the goal, an owner instruction, an amendment or the ruling behind one.
    redefines = {a["decision"] for a in amendments if a.get("decision")} | {"goal"}
    done = settled(run, quality) if changed & rewords.keys() else set()
    for key in sorted(changed):
        spreads = key in redefines or key.startswith(("directive:", "request:", "amendment:")) and key not in additions
        targets = descendants(edges, [key], () if spreads else area_keys) if prior else {key}
        affected.update(targets)
        # Finished work reached only through the reworded criterion is explained with the change itself, as one list.
        finished = set()
        if reworded := rewords.get(key):
            direct = {key} if key in reworded else descendants(edges, [key], reworded if spreads else reworded | area_keys)
            finished = (targets - direct) & done
        change = {"id": key, "before": old.get(key), "content": inputs.get(key),
                  "areas": sorted(targets & area_keys), "affected": sorted(targets - finished - {key}),
                  "finished": sorted(finished)}
        changes.append({**change, "digest": digest(change),
                        "routine": routine(key, old.get(key), inputs.get(key), moved, additions)})
    snapshot["trail"] = {k: sorted(v) for k, v in edges.items()}
    return snapshot, changes, affected, unresolved


def dispositions(queue, changes, reconsider, first):
    """The reasons given, and the changes still waiting for one. Later reviews can take the changes in batches.
    An affected item is explained once, with the last change that reaches it. The first review covers everything."""
    from persistence import Refusal

    wanted = {item["id"]: item["digest"] for item in queue["changes"]}
    wanted.update(dict.fromkeys(queue["reconsider"]))
    result = {}
    for key, digest, action, reason in [*changes, *((k, None, a, r) for k, a, r in reconsider)]:
        if key in result or key not in wanted or wanted[key] != digest:
            raise Refusal(f"{key}: stale, unknown or repeated review input; inspect next again")
        if action not in ("retain", "revise", "supersede", "retire") or len(reason.split()) < 3:
            raise Refusal(f"{key}: explain why to retain, revise, supersede or retire it")
        result[key] = {"action": action, "reason": reason.strip()}
    waiting = {item["id"] for item in queue["changes"]} - result.keys()
    given = [item for item in queue["changes"] if item["id"] in result]
    if first or not given:
        missing = sorted(wanted.keys() - result.keys())
    else:
        def reaches(items):
            return {key for item in items for key in (*item["affected"], *item.get("candidates", []))}

        later = reaches(item for item in queue["changes"] if item["id"] in waiting)
        missing = sorted(reaches(given).intersection(queue["reconsider"]) - later - result.keys())
    if missing:
        raise Refusal("supply --change ID DIGEST ACTION REASON for each changed input and --reconsider ID ACTION REASON "
                      "for each affected descendant: " + ", ".join(missing))
    return result, waiting


def reviewed(queue, prior, waiting):
    """The snapshot to save. A batch saves only the changes it settles and keeps every link, so the rest stay due
    and routine work waits for the last batch."""
    snapshot = queue["snapshot"]
    trail = snapshot.pop("trail")
    if not waiting:
        return snapshot
    settled = {item["id"]: item["content"] for item in queue["changes"] if item["id"] not in waiting}
    inputs = {key: content for key, content in {**prior["inputs"], **settled}.items() if content is not None}
    return {**snapshot, "goal": prior["goal"], "inputs": inputs, "edges": trail}


def unbroken(plan, areas, coverage):
    """Criteria that share a deliverable and the same decision prerequisites need distinct designs."""
    criteria = {key for key in areas if key.startswith("R")}
    routes = {route["topic"]: route["after"] for route in plan.get("decisionRoutes", [])}
    citations = {}
    for key in criteria.intersection(coverage):
        item = coverage[key]
        if item["kind"] in ("decision", "conditional"):
            ids = [item["detail"]] if item["kind"] == "decision" else routes[item["detail"]]
            citations.setdefault(frozenset(ids), set()).add(key)
    repeated = {key for refs in citations.values() if len(refs) > 1 for key in refs}
    producers = {t["name"] for t in plan["tasks"] if t["type"] != "verifier" and not t.get("support")}
    covered = set()
    designs = {}
    for item in items(plan):
        if producers.intersection(item.get("tasks", [])):
            covered.update(set(item["criteria"]) - repeated)
        elif item.get("tasks"):
            continue
        topic = " ".join(item["outcome"].casefold().split())
        designs.setdefault(topic, set()).update(criteria.intersection(item["criteria"]))
    for refs in designs.values():
        if len(refs) == 1:
            covered.update(refs)
    return sorted(criteria - covered)


def checked(run):
    """The tasks some planned check covers: a verifier's target and everything a final check waits on."""
    out = set()
    for name, task in run.tasks.items():
        if task["type"] != "verifier" or run.superseded(name):
            continue
        targets = [task["verifies"]] if task.get("verifies") else task.get("dependsOn", [])
        for wanted in targets:
            out.update(run.leaves(wanted))
    return out


def task_blockers(run, name):
    """What keeps an unfinished task from starting now: the tasks it waits on and the open asks that hold it.
    Empty when it can start, runs or is reserved."""
    row = run.rows[name]
    if row["status"] == "running" or row["reserved"]:
        return []
    asks = [ask["id"] for ask in run.decision_hold(row)]
    waits = run.unmet(row)
    if asks or waits:
        return waits + asks
    startable = (run.holdable(row) and not run.plan_hold(row) and not run.final_hold(row)
                 and row["attempts"] < run.limit(row))
    return [] if startable else [name]


def evaluate(run):
    entries = {e["id"] for e in (run.ledger or {}).get("entries", [])}
    opened = {ask["id"] for ask in run.asks}
    covered = checked(run)
    outcomes, actionable, faults = [], [], []
    for item in items(run.plan):
        ident, criteria = item["id"], ", ".join(item["criteria"])
        tasks = list(dict.fromkeys(leaf for name in item.get("tasks", []) for leaf in run.leaves(name)))
        blockers, unchecked = [], []
        if tasks:
            state = "planned"
            pending = [name for name in tasks if run.uncleared(name)]
            waits = {name: task_blockers(run, name) for name in pending}
            if not pending:
                horizon = "done"
            elif any(not found for found in waits.values()):
                horizon = "current"
            else:
                horizon = "upcoming"
                blockers = list(dict.fromkeys(ref for found in waits.values() for ref in found))
            unchecked = [name for name in tasks if run.tasks[name]["type"] != "verifier" and name not in covered]
        else:
            horizon = "remaining"
            for ref in item.get("after", []):
                if DECISION.fullmatch(ref):
                    if ref not in entries:
                        fault = f"{ident}: after names {ref}, which is not in the decision ledger"
                        faults.append(fault)
                        blockers.append(ref)
                        actionable.append({"id": f"{ident}:{ref}", "criteria": item["criteria"],
                                           "what": f"the outcome breakdown is inconsistent: {fault}",
                                           "do": "Correct plan.outcomes or the ledger, then sync."})
                    elif ref in opened:
                        blockers.append(ref)
                else:
                    blockers += [leaf for leaf in run.uncleared(ref) if leaf not in blockers]
            state = "blocked" if blockers else "unplanned"
            if state == "unplanned":
                actionable.append({"id": ident, "criteria": item["criteria"],
                                   "what": f"{ident} ({criteria}) has no tasks and nothing in its way: "
                                           f"{' '.join(item['outcome'].split())}", "do": PLAN_IT})
        if unchecked:
            actionable.append({"id": ident, "criteria": item["criteria"],
                               "what": f"{ident} ({criteria}): no check covers {', '.join(unchecked)}",
                               "do": "Add them to the final check's dependsOn or give them a verifier, then sync, "
                                     "so their result is checked before the goal is accepted."})
        key = run.meta.get("planKeys", {}).get("labels", {}).get(ident)
        outcomes.append({"id": ident, "key": key, "outcome": item["outcome"], "criteria": item["criteria"], "horizon": horizon,
                         "state": state, "tasks": tasks, "blockers": blockers, "unchecked": unchecked})
    return {"outcomes": outcomes, "blockers": {o["id"]: o["blockers"] for o in outcomes if o["blockers"]},
            "actionable": actionable, "fault": "; ".join(faults) or None,
            "acceptsGoal": not faults and all(o["horizon"] == "done" and not o["unchecked"] for o in outcomes)}

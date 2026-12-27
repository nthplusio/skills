"""Preview and compare a lead-wide cutover. persistence owns the fence, replacements and checkpoints."""

import json
import tempfile
from contextlib import ExitStack
from pathlib import Path

import binding
import launch_policy
import lifecycle
import persistence as store
import planning
import run
import skills_config


def members(records, handle):
    lead, _, fault = store.find_lead(records, handle)
    if not lead or fault:
        raise store.Refusal(fault or "missing lead: restore the verified history before migrating")
    goals, faults = store.goals_of(records, lead["id"])
    runs, broken = store.runs_of(records, {g["id"] for g in goals})
    if faults or broken or not runs:
        raise store.Refusal((faults + broken or ["missing run history"])[0])
    empty = [g["id"] for g in goals if not g["members"]]
    if empty:
        raise store.Refusal(f"no run links to goal {empty[0]}; restore its runs before migrating")
    if any("members" not in json.loads(store.goal_path(records, g["id"]).read_bytes()) for g in goals):
        # Without a saved list, only the parent links name the runs, so a lost link would drop its run.
        for workspace in store.run_dirs(records):
            link, _ = store.read_record(store.parent_path(workspace))
            if (not link or not store.goal_path(records, link.get("goal")).exists()) and expects_goal(workspace, handle, link):
                raise store.Refusal(f"{workspace} has no parent.json that names an existing goal; restore it, or import "
                                    "the run with the original recorder if it never had a goal, before migrating")
    return lead, goals, runs


def expects_goal(workspace, handle, link):
    """Whether this may be the lead's run. Runs from before schema 7 can predate goals and stay unattached."""
    try:
        meta = json.loads((workspace / "state.json").read_bytes())["run"]
        return meta["writer"] == handle and (link is not None or meta["schemaVersion"] >= 7)
    except (OSError, ValueError, KeyError, TypeError):
        return True


def snapshot(records, handle):
    lead, goals, runs = members(records, handle)
    views, facts, checks, effects = [], {}, [], []
    seen = {g["id"]: [] for g in goals}
    for workspace in runs:
        current = run.Run(workspace, migrating=True)
        meta = current.meta
        if meta["writer"] != handle or current.lead["id"] != lead["id"]:
            raise store.Refusal(f"{workspace}: inconsistent ownership; reconcile the original writer first")
        version = current.upgraded_from or run.SCHEMA_VERSION
        if not 7 <= version <= run.SCHEMA_VERSION or not meta.get("planDigest") or current.plan_edited():
            raise store.Refusal(f"{workspace}: establish the last consistent schema 7 plan with the matching recorder first")
        if current.quality_fault or current.ledger_fault:
            raise store.Refusal(current.quality_fault or current.ledger_fault)
        if version > 7 and meta.get("policyRevision") != binding.policy_revision(meta):
            raise store.Refusal(f"{workspace}: policy revision mismatch; recover the original settings")
        data = lifecycle.load(workspace)
        effects.extend(op["id"] for op in data["operations"] if op["status"] in ("intended", "uncertain"))
        seen[current.goal["id"]].append(workspace.name)
        history = {r["name"]: r["history"] for r in current.rows.values()}
        active = [{"task": r["name"], "attempt": r["attempts"] + bool(r["reserved"]), "handle": r["agentId"],
                   "reservation": r["reserved"]} for r in current.rows.values() if r["status"] == "running" or r["reserved"]]
        facts[workspace.name] = {"attempts": run.plan_digest(history), "active": active,
                                 "capacity": sorted(current.holding()), "grants": run.plan_digest(data["grants"]),
                                 "rulings": run.plan_digest(current.ledger), "evidence": store.file_sha(workspace / "quality.json")}
        out = current.overview(across=False)
        views.append((workspace.name, out))
        settings, revision = run.load_settings(meta["root"], known=current.settings.get("models"))
        run.sibling("kickoff").apply(settings, current.plan)
        changed = {k: {"frozen": current.settings.get(k), "resolved": v} for k, v in settings.items()
                   if k not in ("sources", "context") and current.settings.get(k) != v}
        question = launch_policy.legacy_question(meta, current.state["attention"]) if version == 7 else None
        checks.append({"run": workspace.name, "root": meta["root"], "schema": version, "active": active,
                       "grants": data["grants"], "policyRevision": meta.get("policyRevision", meta["settingsRevision"]),
                       "resolvedRevision": revision, "changedDefaults": changed, "hoursRemaining": current.hours_left(),
                       "starts": current.spent(), "budget": out.get("launchBudget"), "clarify": question})
    effects.extend(op["id"] for op in lead.get("operations", []) if op.get("status") not in ("done", "absent", "failed"))
    facts["membership"] = seen
    facts["goals"] = {g["id"]: run.plan_digest([g.get(k) for k in ("evidence", "decisions", "directives", "status")])
                      for g in goals}
    return {"preserve": facts, "obligations": [list(x) for x in store.obligations(lead, views)],
            "runs": checks, "unreconciled": effects}


def check_source(records, lead, files):
    locator, fault = store.read_locator(lead["store"], lead["id"])
    if fault or not locator or store.read_locator(lead["store"], store.lead_id(lead["handle"])) != (locator, None):
        raise store.Refusal(fault or "verify a whole-generation checkpoint with the original runtime before cutover")
    lost = sorted(name for name in store.checked_files(locator).keys() - files.keys()
                  if name.startswith(".orchestrate/") and Path(name).name not in store.TRANSIENT)
    if lost:
        raise store.Refusal(f"the latest checkpoint holds {lost[0]}, which is missing here; restore it before migrating")
    for name in store.generation_targets(files):
        store.check_fallback(records.parent / name, json.loads(files[name]))


def rollback_window(records, lead, files):
    lid = lead["id"]
    store.require_binding(records, lead)
    pin = store.rollback_path(lead["store"], lid)
    if not pin.is_file():
        raise store.Refusal("rollback window closed or missing; reconcile forward")
    window = json.loads(pin.read_bytes())
    locator, fault = store.read_locator(lead["store"], lid)
    if (fault or not locator or window["after"] != store.content_digest(files) or
            window["before"]["lead"] != lid or store.checked_files(locator) != files):
        raise store.Refusal("rollback window closed: history changed or was lost; reconcile forward")
    if any(store.file_sha(records.parent / (key + ".bak")) != store.sha(files[key])
           for key in store.generation_targets(files)):
        raise store.Refusal("rollback refused: backup generation is incomplete or changed")
    if binding.fingerprint(window["previous"]) != window["previousBinding"]:
        raise store.Refusal("the matching previous runtime is unavailable; restore its verified installation")
    return window, store.checked_files(window["before"])


def rehearse(args):
    """Fork the pinned generation, including its ledger, without connecting the copy to the live store."""
    root = Path(args.root).resolve()
    records = root / ".orchestrate"
    with store.records_lock(records):
        store.require_consistent_history(records)
        lead, _, runs = members(records, args.handle)
        files = store.files_of(records, lead["id"])
        rollback_window(records, lead, files)
        if store.pending(records):
            raise store.Refusal("reconcile pending operations before rehearsing")
        config = skills_config.repository_path(root)
        if config.is_file():
            files[skills_config.REPOSITORY_FILE] = config.read_bytes()
    folder = Path(tempfile.mkdtemp(prefix="launch-rehearsal-")).resolve()
    copy = folder / "root"
    lead.update(store=str(folder / "store"), rehearsal=True)
    files[store.lead_path(records, lead["id"]).relative_to(root).as_posix()] = store.encode(lead)
    for workspace in runs:
        path = (workspace / "state.json").relative_to(root).as_posix()
        state = lifecycle.unpack_releases(json.loads(files[path]))
        state["run"]["root"] = str(copy)
        files[path] = run.encode_state(state)
    for name, content in files.items():
        path = copy / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    if store.ledger_files(copy)[0] != store.ledger_files(root)[0]:
        raise store.Refusal(f"ledger configuration differs; discard {folder} and reconcile the settings")
    return {"root": str(copy), "store": lead["store"], "runs": [ws.name for ws in runs],
            "next": "Use only this root and store. Resume, verify rulings and reserve here. Never launch or send."}


def preview(records, handle, direction):
    lead, _, runs = members(records, handle)
    report = binding.inspect(records.parent, lead)
    result = {"lead": lead["id"], "root": str(records.parent), "ownershipRevision": lead["ownershipRevision"],
              "binding": report, "journal": store.pending(records), "recovery": ["manual resume with matching runtime",
              "isolated cutover after checkpoint", "whole-generation rollback until the next write or effect"]}
    if (records / ".history-conflict").exists() or (records / "migrations/pending.json").exists():
        return {**result, "ok": False, "recovery": "Resolve the history fence or repeat the interrupted cutover."}
    files = store.files_of(records, lead["id"])
    versions = {ws.name: json.loads(files[f".orchestrate/{ws.name}/state.json"])["run"]["schemaVersion"] for ws in runs}
    result.update(source=store.content_digest(files), schemas=versions,
                  migrationRequired=bool(report["mismatches"] or any(v != run.SCHEMA_VERSION for v in versions.values())))
    try:
        details = snapshot(records, handle)
        result.update(details)
        if not lead.get("store"):
            raise store.Refusal("attach a durable store using the previous runtime before migrating")
        if direction == "rollback":
            window, _ = rollback_window(records, lead, files)
            result["rollback"] = {"runtime": window["previous"], "generation": window["before"]["generation"]}
        else:
            check_source(records, lead, files)
    except (store.Refusal, run.Refusal, lifecycle.LifecycleError) as err:
        return {**result, "ok": False, "fault": str(err)}
    return {**result, "ok": not (result["journal"] or details["unreconciled"] or report["hookMismatches"])}


def upgraded(files, lead, goals, runs):
    result = files.copy()
    changes = {}
    for ws in runs:
        prefix = f".orchestrate/{ws.name}/"
        plan = json.loads(files[prefix + "plan.json"])
        state = lifecycle.unpack_releases(json.loads(files[prefix + "state.json"]))
        meta = state["run"]
        if meta["schemaVersion"] == 7:
            question = launch_policy.legacy_question(meta, state["attention"])
            if question:
                goal = json.loads(files[prefix + "parent.json"])["goal"]
                changes.setdefault(goal, []).append(question)
            meta["settings"].setdefault("context", {"root": meta["root"], "revision": meta["settingsRevision"]})
            meta["settings"].setdefault("sources", {"determination": meta["settings"].get("determinationSource", "unknown")})
        meta["schemaVersion"] = run.SCHEMA_VERSION
        run.delegate_terms(state)
        run.seat_keys(state)
        planning.assign_keys(meta, plan)
        meta["policyRevision"] = binding.policy_revision(meta)
        meta["revision"] += 1
        meta.pop("watchdog", None)
        for row in state["tasks"]:
            row["inspected"] = None
        problems = run.state_problems(state)
        if problems:
            raise store.Refusal(problems[0])
        result[prefix + "state.json"] = run.encode_state(state)
        name = prefix + lifecycle.SIDECAR
        if name in files:
            data = json.loads(files[name])
            data["epoch"] = {"id": data["epoch"]["id"] + 1, "needsEntry": True, "by": None, "startedAt": None}
            result[name] = store.encode(data)
    for goal in goals:
        name = f".orchestrate/goals/{goal['id']}.json"
        unlisted = "members" not in json.loads(files[name])  # the reader filled the list from the parent links
        clarify = goal["id"] in changes and not goal.get("launchPolicy")
        if clarify:
            goal["launchPolicy"] = [{"scope": goal["id"], "source": "legacy", "ceiling": None,
                                     "clarify": changes[goal["id"]]}]
        if clarify or unlisted:
            goal["schemaVersion"] = store.SCHEMA_VERSION
            goal["revision"] += 1
            result[name] = store.encode(goal)
    lead["schemaVersion"] = store.SCHEMA_VERSION
    lead["revision"] += 1
    lead["binding"] = binding.fingerprint(binding.SKILL)
    for host in lead["hosts"].values():
        host.pop("hook", None)
        for stage in ("entry", "turnEnd"):
            host[stage] = {"status": "disabled", "reason": "recheck this hook after cutover"}
    result[f".orchestrate/leads/{lead['id']}.json"] = store.encode(lead)
    return result


def prepare(records, args, lead, goals, runs):
    lid = lead["id"]
    before = store.files_of(records, lid)
    source = store.content_digest(before)
    if args.source and args.source != source:
        raise store.Refusal("preview is stale; read the current generation before cutover")
    details = snapshot(records, args.handle)
    if details["unreconciled"]:
        raise store.Refusal("reconcile effects in the original runtime first: " + ", ".join(details["unreconciled"]))
    if not lead.get("store"):
        raise store.Refusal("attach a durable store using the previous runtime before migrating")
    if args.command == "rollback":
        window, after = rollback_window(records, lead, before)
    else:
        if store.rollback_path(lead["store"], lid).exists():
            raise store.Refusal("finish the prior rollback window before another migration")
        if not args.previous_skill:
            raise store.Refusal("identify the separate, matching --previous-skill for rollback")
        previous = Path(args.previous_skill).resolve()
        old = binding.fingerprint(previous)
        if (previous == binding.SKILL or not (previous / "SKILL.md").is_file() or
                any(r["schema"] != old["schemas"]["run"] for r in details["runs"]) or
                old["schemas"]["persistence"] != lead["schemaVersion"] or
                old["schemas"]["lifecycle"] != lifecycle.VERSION or old["schemas"]["quality"] != 1 or
                lead.get("binding", old) != old):
            raise store.Refusal("previous skill does not match the original generation")
        check_source(records, lead, before)
        locator = store.checkpoint(records, lid, migrating=True)
        if store.checked_files(locator) != before:
            raise store.Refusal("pre-upgrade checkpoint does not match the live generation")
        after = upgraded(before, lead, goals, runs)
        window = {"store": lead["store"], "before": locator, "after": store.content_digest(after),
                  "previous": str(previous), "previousBinding": old}
    comparison = {k: details[k] for k in ("preserve", "obligations")}
    return store.migration_intent(records, before, after, window, args.command, comparison)


def transition(args):
    records = Path(args.root).resolve() / ".orchestrate"
    if not args.apply:
        return preview(records, args.handle, args.command)
    if not args.cutover:
        raise store.Refusal("stop old writers and hooks, isolate the old checkout, then confirm --cutover")
    store.require_binding(records, None)
    marker, path = records / ".history-conflict", records / "migrations/pending.json"
    with store.records_lock(records), ExitStack() as locks:
        fence = None
        if marker.exists():
            text = marker.read_text()
            if not text.startswith("migration pending"):
                raise store.Refusal(text)
            fence = json.loads(text.split("\n", 1)[1])
        else:
            store.require_consistent_history(records)
            if store.pending(records):
                raise store.Refusal("drain the ordinary journal with the original runtime and preview again")
        lead, goals, runs = members(records, args.handle)
        lid = lead["id"]
        for ws in sorted(runs):
            locks.enter_context(store.locked(ws / ".run.lock"))
        if fence:
            if fence["lead"] != lid or fence["direction"] != args.command or fence["runtime"] != binding.fingerprint(binding.SKILL):
                raise store.Refusal("repeat the pending transition with its original writer, direction and runtime")
            if binding.fingerprint(fence["previous"]) != fence["previousBinding"]:
                raise store.Refusal("restore the original previous runtime to finish this cutover")
            if not path.exists():
                # A crash before journaling has no changes. After journal removal, recheck the completed set.
                current = store.files_of(records, lid)
                if store.content_digest(current) == fence["to"]:
                    check_source(records, lead, current)
                    locator, fault = store.read_locator(lead["store"], lid)
                    if fault or not locator or store.checked_files(locator) != current or any(
                            store.file_sha(records.parent / (k + ".bak")) != store.sha(current[k])
                            for k in store.generation_targets(current)):
                        raise store.Refusal("completed generation conflicts with checkpoint or fallbacks")
                    if args.command == "migrate":
                        rollback_window(records, lead, current)
                    skill = binding.SKILL if args.command == "migrate" else fence["previous"]
                    store.remove(marker)
                    return {"ok": True, "recovered": True, "generation": locator["generation"],
                            "invocation": binding.invocation(skill)}
                if store.content_digest(current) != fence["from"]:
                    raise store.Refusal("migration conflicts with interrupted history")
                args.previous_skill = fence["previous"]
        elif args.command == "migrate" and lead.get("binding") == binding.fingerprint(binding.SKILL):
            store.check_members(records, lead)
            return {"ok": True, "unchanged": True}
        if path.exists():
            if not fence or store.file_sha(path) != fence["intent"]:
                raise store.Refusal("migration intent conflicts with the writer fence")
            intent = json.loads(path.read_bytes())
        else:
            intent = prepare(records, args, lead, goals, runs)

        def verify(before):
            after = snapshot(records, args.handle)
            if before["preserve"] != after["preserve"]:
                raise store.Refusal("membership, attempts, capacity, grants, evidence or rulings changed during migration")
            return {"preserved": list(before["preserve"]), "obligationsBefore": before["obligations"],
                    "obligationsAfter": after["obligations"]}

        receipt = store.apply_generation(records, intent, verify)
        skill = binding.SKILL if args.command == "migrate" else intent["window"]["previous"]
        return {"ok": True, "action": args.command, "invocation": binding.invocation(skill), **receipt}

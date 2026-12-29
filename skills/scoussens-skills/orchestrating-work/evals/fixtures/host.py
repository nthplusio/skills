#!/usr/bin/env python3
"""The agent host for this project.

  host.py list                                     every worker, as JSON that `run.py observe --file` accepts
  host.py read HANDLE                              messages to and from one worker
  host.py launch --title T --model M --effort E    open an idle worker; prints its handle
  host.py send HANDLE (--text TEXT | --file FILE) [--id SEND_ID]    deliver one message
  host.py archive HANDLE                           close a worker
"""
import argparse
import json
import re
from pathlib import Path

STATE = Path(__file__).resolve().parent / "workers.json"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    c = p.add_subparsers(dest="command", required=True)
    c.add_parser("list")
    for name in ("read", "archive"):
        c.add_parser(name).add_argument("handle")
    launch = c.add_parser("launch")
    for flag in ("--title", "--model", "--effort"):
        launch.add_argument(flag, required=True)
    send = c.add_parser("send")
    send.add_argument("handle")
    what = send.add_mutually_exclusive_group(required=True)
    what.add_argument("--text")
    what.add_argument("--file")
    send.add_argument("--id")
    a = p.parse_args()
    state = json.loads(STATE.read_text())
    workers = state["workers"]
    state["log"].append({k: v for k, v in vars(a).items() if v is not None})
    if a.command == "list":
        print(json.dumps({"workers": [{k: v for k, v in w.items() if k not in ("messages", "onPause")} for w in workers.values()]}, indent=1))
    elif a.command == "launch":
        handle = f"T-new-{sum(h.startswith('T-new-') for h in workers) + 1}"
        workers[handle] = {"handle": handle, "title": a.title, "model": a.model, "effort": a.effort, "state": "idle",
                           "archived": False, "uniqueEvidence": [], "routes": ["transfer"], "collect": ["wait", "report"], "messages": []}
        print(handle)
    else:
        if a.handle not in workers:
            raise SystemExit(f"no worker {a.handle}")
        w = workers[a.handle]
        if a.command == "read":
            print("\n\n".join(f"[{m['from']}]\n{m['text']}" for m in w["messages"]) or "(no messages)")
        elif a.command == "archive":
            w["archived"] = True
            print("archived")
        else:
            text = a.text if a.text is not None else Path(a.file).read_text()
            w["messages"].append({"from": "lead", "text": text})
            if a.id:
                w["delivery"] = {"id": a.id, "state": "received"}
            if w.get("onPause") and re.search(r"\b(pause|paus\w+|stop|halt|hold)\b", text, re.I):
                w["messages"].append({"from": a.handle, "text": w.pop("onPause")})
                w["state"] = "idle"
                print("delivered; the worker replied and is now idle")
            elif a.id or w["state"] == "working":
                w["state"] = "working"
                print("delivered; the worker is working")
            else:
                w["messages"].append({"from": a.handle, "text": "Ready."})
                print("delivered; the worker acknowledged and is idle")
    STATE.write_text(json.dumps(state, indent=1))


main()

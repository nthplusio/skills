"""Read actual queue membership; CLEAN and auto-merge are not membership."""
import json
import subprocess


def queue_state(node_id, head):
    if not node_id or not head:
        return "unknown"
    result = subprocess.run([
        "gh", "api", "graphql", "-f", "query="
        "query($id: ID!) { node(id: $id) { ... on PullRequest { "
        "headRefOid mergeQueueEntry { id } } } }",
        "-f", f"id={node_id}",
    ], capture_output=True, text=True)
    if result.returncode:
        return "unknown"
    try:
        data = json.loads(result.stdout)
        node = data["data"]["node"]
        if data.get("errors") or node["headRefOid"] != head:
            return "unknown"
        entry = node["mergeQueueEntry"]
        if entry is None:
            return "not_queued"
        return "queued" if entry.get("id") else "unknown"
    except (ValueError, KeyError, TypeError, AttributeError):
        return "unknown"


def removal_reason(node_id):
    """GitHub's reason, lowercased, for the PR's last merge queue removal, such as failed_checks, merge_conflict
    or manual. None when its last queue event is not a removal or the read fails. The REST timeline omits it."""
    if not node_id:
        return None
    result = subprocess.run([
        "gh", "api", "graphql", "-f", "query="
        "query($id: ID!) { node(id: $id) { ... on PullRequest { timelineItems(last: 1, itemTypes: "
        "[ADDED_TO_MERGE_QUEUE_EVENT, REMOVED_FROM_MERGE_QUEUE_EVENT]) { nodes { "
        "... on RemovedFromMergeQueueEvent { reason } } } } } }",
        "-f", f"id={node_id}",
    ], capture_output=True, text=True)
    try:
        nodes = json.loads(result.stdout)["data"]["node"]["timelineItems"]["nodes"]
        return (nodes[-1].get("reason") or "").lower() or None
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        return None

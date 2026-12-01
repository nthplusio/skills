#!/usr/bin/env bash
# Reports which merged PRs are deployed in each environment, by git ancestry.
#
# A PR is in a service's build when its merge commit is an ancestor of (or
# equal to) the commit that build was made from. This is exact for squash,
# rebase and merge-commit merges alike, because GitHub's mergeCommit is the
# commit that landed on the base branch. It under-reports when a build comes
# from a branch that received the change by cherry-pick (a release branch,
# say): the cherry-picked commit is a different commit. SKILL guidance says
# to disclose that case rather than guess.
#
# Usage: check_deployed.sh <target-checkout> <merged.json> <environments.json>
#   <merged.json>       output of find_merged_prs.sh (needs number, mergeCommit)
#   <environments.json> {"<env-id>": {"label": "Acme Test",
#                          "source": "the health page, 8:47 PM CST",
#                          "services": {"web": "1a2b3c4", "api": "5d6e7f8"}}}
#
# Output: JSON {"<env-id>": {"label", "source", "services": {"<name>": "<full sha>"},
#   "prs": {"<number>": ["<service>", ...]}}} — each PR lists the services whose
#   build contains it, empty when none does. Exit 3 when a commit can't be
#   resolved: a wrong answer from a shallow or stale clone looks like "not live".
set -euo pipefail

REPO_DIR="${1:?usage: check_deployed.sh <target-checkout> <merged.json> <environments.json>}"
MERGED="${2:?merged.json required}"
ENVS="${3:?environments.json required}"
git_(){ git -C "$REPO_DIR" "$@"; }

if [[ "$(git_ rev-parse --is-shallow-repository)" == true ]]; then
  echo "error: $REPO_DIR is a shallow clone, so ancestry checks can report deployed PRs as not live. Run: git -C '$REPO_DIR' fetch --unshallow origin" >&2
  exit 3
fi

resolve() {
  local sha
  if sha=$(git_ rev-parse --verify --quiet "$1^{commit}"); then echo "$sha"; return; fi
  git_ fetch --quiet origin "$1" 2>/dev/null || true
  git_ rev-parse --verify --quiet "$1^{commit}" || {
    echo "error: commit $1 is not in $REPO_DIR. Fetch the branch it was built from (git -C '$REPO_DIR' fetch origin <branch>) and rerun." >&2
    return 3
  }
}

if jq -e 'map(select(.mergeCommit.oid == null)) | length > 0' "$MERGED" >/dev/null; then
  echo "error: some PRs in $MERGED have no mergeCommit.oid; regenerate it with find_merged_prs.sh." >&2
  exit 3
fi

out='{}'
while IFS= read -r env; do
  services='{}'
  while IFS=$'\t' read -r name ref; do
    sha=$(resolve "$ref") || exit 3
    services=$(jq --arg n "$name" --arg s "$sha" '.[$n]=$s' <<<"$services")
  done < <(jq -r --arg e "$env" '.[$e].services | to_entries[] | [.key, .value] | @tsv' "$ENVS")
  prs='{}'
  while IFS=$'\t' read -r num commit; do
    commit=$(resolve "$commit") || exit 3
    hits='[]'
    while IFS=$'\t' read -r name build; do
      if git_ merge-base --is-ancestor "$commit" "$build"; then
        hits=$(jq --arg n "$name" '. + [$n]' <<<"$hits")
      fi
    done < <(jq -r 'to_entries[] | [.key, .value] | @tsv' <<<"$services")
    prs=$(jq --arg k "$num" --argjson v "$hits" '.[$k]=$v' <<<"$prs")
  done < <(jq -r '.[] | [(.number|tostring), .mergeCommit.oid] | @tsv' "$MERGED")
  out=$(jq --arg e "$env" --argjson s "$services" --argjson p "$prs" --slurpfile envs "$ENVS" \
    '.[$e]={label: ($envs[0][$e].label // $e), source: ($envs[0][$e].source // null), services: $s, prs: $p}' <<<"$out")
done < <(jq -r 'keys_unsorted[]' "$ENVS")
echo "$out"

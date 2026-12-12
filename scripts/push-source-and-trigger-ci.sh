#!/usr/bin/env bash
# 一键推送私有源码仓 BabyLink 并同步更新公开 CI 仓 babylink-releases 触发云端门禁
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CI_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
SOURCE_DIR="${BABYLINK_SOURCE_DIR:-$(cd "${CI_DIR}/.." && pwd)/BabyLink}"
GITHUB_OWNER="${GITHUB_OWNER:-CodeEagle}"
PRIVATE_REPO="${GITHUB_OWNER}/BabyLink"
PUBLIC_CI_REPO="${GITHUB_OWNER}/babylink-releases"
NOTE="${1:-BabyLink PocketJS, Zero-Demo, Google Bumble BLE & Fastlane check_all cloud verification}"

case "$GITHUB_OWNER" in
  invokerlaw)
    SSH_KEY="${SSH_KEY:-/Users/lincoln/.ssh/id_ed25519_invokerlaw}"
    ;;
  Lovappen)
    SSH_KEY="${SSH_KEY:-/Users/lincoln/.ssh/id_ed25519_tryjoy}"
    ;;
  *)
    SSH_KEY="${SSH_KEY:-/Users/lincoln/.ssh/id_ed25519}"
    ;;
esac

SSH_CMD="ssh -F /dev/null -i ${SSH_KEY} -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=15 -o ServerAliveInterval=10 -o UserKnownHostsFile=/Users/lincoln/.ssh/known_hosts -o StrictHostKeyChecking=accept-new -p 443"

run_git() {
  GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 GIT_SSH_COMMAND="$SSH_CMD" git "$@"
}

echo "==> [1/3] Pushing Private Source Repo (${PRIVATE_REPO}) via SSH 443..."
run_git -C "$SOURCE_DIR" push origin main
SHA="$(run_git -C "$SOURCE_DIR" rev-parse HEAD)"
NOW_UTC="$(date -u +"%Y-%m-%dT%H:%M:%SZ")"

echo "==> [2/3] Updating source-target.json -> ${SHA:0:7} & Pushing Public CI Repo (${PUBLIC_CI_REPO})..."
python3 - "${CI_DIR}/source-target.json" "${PRIVATE_REPO}" "${SHA}" "${NOTE}" "${NOW_UTC}" <<'PY'
import json, sys
path, repo, sha, note, updated_at = sys.argv[1:]
payload = {
    "repository": repo,
    "branch": "main",
    "source_sha": sha,
    "note": note,
    "updated_at": updated_at,
}
with open(path, "w", encoding="utf-8") as fh:
    json.dump(payload, fh, indent=2, ensure_ascii=False)
    fh.write("\n")
PY

run_git -C "$CI_DIR" add source-target.json
run_git -C "$CI_DIR" -c user.name="${GITHUB_OWNER}" -c user.email="${GITHUB_OWNER}@users.noreply.github.com" \
  commit -m "ci(source-target): bump BabyLink to ${SHA:0:7}" || true
run_git -C "$CI_DIR" push origin main
echo "[ok] Triggered ${PUBLIC_CI_REPO} CI for source_sha=${SHA}"

if command -v gh >/dev/null 2>&1; then
  echo "==> [3/3] Watching Cloud GitHub Actions Run..."
  sleep 4
  RUN_ID="$(gh run list --repo "$PUBLIC_CI_REPO" --workflow source-ci.yml --limit 1 --json databaseId --jq '.[0].databaseId // ""' || true)"
  if [[ -n "$RUN_ID" ]]; then
    gh run watch "$RUN_ID" --repo "$PUBLIC_CI_REPO" --interval 15 --exit-status || {
      echo "[!] Run ${RUN_ID} failed — fetching ci-status diagnostics..."
      run_git -C "$CI_DIR" fetch origin refs/heads/ci-status:refs/remotes/origin/ci-status --force || true
      run_git -C "$CI_DIR" show origin/ci-status:latest.json || true
      exit 1
    }
    run_git -C "$CI_DIR" fetch origin refs/heads/ci-status:refs/remotes/origin/ci-status --force || true
    echo "==> Latest Cloud CI Summary (ci-status):"
    run_git -C "$CI_DIR" show origin/ci-status:latest.json || true
  fi
fi

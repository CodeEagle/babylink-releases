#!/usr/bin/env bash
# 首次一键在 GitHub 创建私有源码仓 <owner>/BabyLink 与公开 CI 仓 <owner>/babylink-releases，
# 自动绑定只读 Deploy Key (BABYLINK_SOURCE_KEY)，通过 SSH 443 推送并触发首轮云端门禁
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

GITHUB_OWNER="${GITHUB_OWNER:-CodeEagle}"
PRIVATE_REPO="${GITHUB_OWNER}/BabyLink"
PUBLIC_CI_REPO="${GITHUB_OWNER}/babylink-releases"
SOURCE_DIR="/Users/lincoln/Develop/GitHub/AppStore/BabyLink"
CI_DIR="/Users/lincoln/Develop/GitHub/AppStore/babylink-releases"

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

SSH_CMD="ssh -F /dev/null -i ${SSH_KEY} -o IdentitiesOnly=yes -o BatchMode=yes -o UserKnownHostsFile=/Users/lincoln/.ssh/known_hosts -o StrictHostKeyChecking=accept-new -p 443"

run_git() {
  GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 GIT_SSH_COMMAND="$SSH_CMD" git "$@"
}

echo "==> [1/4] Checking / Creating GitHub Repositories (${PRIVATE_REPO} & ${PUBLIC_CI_REPO})..."
gh auth switch -h github.com -u "$GITHUB_OWNER" >/dev/null 2>&1 || true
if ! gh repo view "$PRIVATE_REPO" >/dev/null 2>&1; then
  gh repo create "$PRIVATE_REPO" --private --description "BabyLink · 敏宝成长与微前端护理系统 (Private Source)"
fi
if ! gh repo view "$PUBLIC_CI_REPO" >/dev/null 2>&1; then
  gh repo create "$PUBLIC_CI_REPO" --public --description "BabyLink — Public Cloud CI, PocketJS, Google Bumble BLE & Fastlane Verification Gate"
fi

echo "==> [2/4] Provisioning Read-Only Deploy Key -> BABYLINK_SOURCE_KEY..."
TMP_KEY="$(mktemp -u /tmp/babylink_ci_key.XXXXXX)"
ssh-keygen -t ed25519 -N "" -C "babylink-releases-ci-readonly" -f "$TMP_KEY" >/dev/null
EXISTING_IDS="$(gh api "repos/${PRIVATE_REPO}/keys" --jq '.[] | select(.title == "babylink-releases-ci-readonly") | .id' || true)"
for kid in $EXISTING_IDS; do
  gh api -X DELETE "repos/${PRIVATE_REPO}/keys/${kid}" >/dev/null || true
done
gh repo deploy-key add "${TMP_KEY}.pub" --repo "$PRIVATE_REPO" --title "babylink-releases-ci-readonly"
gh secret set BABYLINK_SOURCE_KEY --repo "$PUBLIC_CI_REPO" < "$TMP_KEY"
rm -f "$TMP_KEY" "${TMP_KEY}.pub"

echo "==> [3/4] Configuring SSH 443 Remotes & Pushing Private Source Repo (${PRIVATE_REPO})..."
run_git -C "$SOURCE_DIR" remote set-url origin "ssh://git@ssh.github.com:443/${PRIVATE_REPO}.git" 2>/dev/null \
  || run_git -C "$SOURCE_DIR" remote add origin "ssh://git@ssh.github.com:443/${PRIVATE_REPO}.git"
run_git -C "$SOURCE_DIR" push -u origin main --force

echo "==> [4/4] Updating source-target.json & Pushing Public CI Repo (${PUBLIC_CI_REPO})..."
SHA="$(run_git -C "$SOURCE_DIR" rev-parse HEAD)"
NOW_UTC="$(date -u +"%Y-%m-%dT%H:%M:%SZ")"
python3 - "${CI_DIR}/source-target.json" "${PRIVATE_REPO}" "${SHA}" "${NOW_UTC}" <<'PY'
import json, sys
path, repo, sha, updated_at = sys.argv[1:]
payload = {
    "repository": repo,
    "branch": "main",
    "source_sha": sha,
    "note": "BabyLink: PocketJS + Zero-Demo bytecode + Google Bumble BLE 5.0 + Fastlane check_all public CI",
    "updated_at": updated_at,
}
with open(path, "w", encoding="utf-8") as fh:
    json.dump(payload, fh, indent=2, ensure_ascii=False)
    fh.write("\n")
PY

run_git -C "$CI_DIR" remote set-url origin "ssh://git@ssh.github.com:443/${PUBLIC_CI_REPO}.git" 2>/dev/null \
  || run_git -C "$CI_DIR" remote add origin "ssh://git@ssh.github.com:443/${PUBLIC_CI_REPO}.git"
run_git -C "$CI_DIR" add source-target.json
run_git -C "$CI_DIR" -c user.name="${GITHUB_OWNER}" -c user.email="${GITHUB_OWNER}@users.noreply.github.com" \
  commit -m "ci(source-target): target BabyLink@${SHA:0:7} for public cloud gates" || true
run_git -C "$CI_DIR" push -u origin main --force

echo "[ok] Bootstrap complete! Watching initial GitHub Actions run..."
sleep 4
RUN_ID="$(gh run list --repo "$PUBLIC_CI_REPO" --workflow source-ci.yml --limit 1 --json databaseId --jq '.[0].databaseId // ""' || true)"
if [[ -n "$RUN_ID" ]]; then
  gh run watch "$RUN_ID" --repo "$PUBLIC_CI_REPO" --interval 15 --exit-status || {
    echo "[!] Run ${RUN_ID} failed — fetching ci-status diagnostics..."
    run_git -C "$CI_DIR" fetch origin refs/heads/ci-status:refs/remotes/origin/ci-status --force || true
    run_git -C "$CI_DIR" show origin/ci-status:latest.json || true
    exit 1
  }
fi

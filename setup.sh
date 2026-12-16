#!/usr/bin/env bash
# Install the tools into a folder in the PATH, named after their tool folder.
# Shell scripts get a symlink. Python scripts get a wrapper that runs them with
# the repo venv (.venv), which uv creates from pyproject.toml. Requires uv.
# Usage: setup.sh [-u] [dir]
#   dir  target folder (default: ~/.local/bin)
#   -u   remove the links and wrappers that point into this repo

set -euo pipefail

REPO_DIR=$(cd "$(dirname "$0")" && pwd)
SCRIPTS=(
  create-branch-from-jira/create-branch.sh
  sn_switcher/sn_switcher.sh
  userconf_switcher/userconf_switcher.sh
  jira_log_bucket/jira_log_bucket.py
  poll/poll_ci.py
  open-jira-ticket/open-jira-ticket.sh
  delete-merged-branches/delete_merged_branches.py
  azure-artifact/azure-artifact.py
)
WRAPPER_MARKER="# Installed by ereader-tooling/setup.sh"

# True if $1 is a wrapper that this script wrote for this repo.
is_wrapper() {
  [ -f "$1" ] && [ ! -L "$1" ] && grep -qxF "$WRAPPER_MARKER" "$1" && grep -qF "$REPO_DIR/" "$1"
}

UNINSTALL=0
if [ "${1:-}" = "-u" ]; then
  UNINSTALL=1
  shift
fi
case "${1:-}" in
  -h | --help)
    sed -n '2,7s/^# \{0,1\}//p' "$0"
    exit 0
    ;;
  -*)
    echo "Error: unknown option: $1" >&2
    exit 1
    ;;
esac
DIR="${1:-$HOME/.local/bin}"
DIR="${DIR%/}"

if [ "$UNINSTALL" = 1 ]; then
  for s in "${SCRIPTS[@]}"; do
    link="$DIR/$(dirname "$s")"
    if { [ -L "$link" ] && [[ "$(readlink "$link")" == "$REPO_DIR/"* ]]; } || is_wrapper "$link"; then
      rm "$link"
      echo "removed $link"
    fi
  done
  exit 0
fi

if ! command -v uv >/dev/null 2>&1; then
  echo "Error: uv is required, see https://docs.astral.sh/uv/" >&2
  exit 1
fi
uv sync --project "$REPO_DIR" --locked

mkdir -p "$DIR"
for s in "${SCRIPTS[@]}"; do
  link="$DIR/$(dirname "$s")"
  if [ -e "$link" ] && [ ! -L "$link" ] && ! is_wrapper "$link"; then
    echo "Warning: $link exists and is not a symlink or a wrapper, skipped" >&2
    continue
  fi
  chmod +x "$REPO_DIR/$s"
  case "$s" in
    *.py)
      # Remove an old symlink first: writing through it would overwrite the script.
      rm -f "$link"
      printf '#!/usr/bin/env bash\n%s\nexec "%s" "%s" "$@"\n' \
        "$WRAPPER_MARKER" "$REPO_DIR/.venv/bin/python" "$REPO_DIR/$s" >"$link"
      chmod +x "$link"
      echo "wrote $link -> $REPO_DIR/$s (with $REPO_DIR/.venv)"
      ;;
    *)
      ln -sfn "$REPO_DIR/$s" "$link"
      echo "linked $link -> $REPO_DIR/$s"
      ;;
  esac
done

case ":$PATH:" in
  *":$DIR:"*) ;;
  *)
    echo "Warning: $DIR is not in your PATH; add it to your shell profile:" >&2
    echo "  export PATH=\"$DIR:\$PATH\"" >&2
    ;;
esac

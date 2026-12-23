#!/bin/bash
# Create and check out a git branch named after a Jira ticket:
#   <type>/<PROJECT>-<id>-<slugified-summary>
# The script first shows the ticket key, summary, issue type and labels.
# Then you pick the type (fzf if available). The default comes from the ticket
# labels (feature, bugfix, hotfix, refacto, misc), then from the issue type.
# The ticket summary is saved as the git description of the branch.
# Then it offers to assign the ticket to you and move it to "In progress".
# If another person is assigned, you override, keep them, or cancel.
#
# If wt (https://worktrunk.dev) is installed, the branch is created
# in a new worktree instead of being checked out in place. You pick the worktree
# folder name (default: the issue key). The folder is in ../worktrees, next to the
# main worktree. At the end, the script shows the "wt switch" command to go there.
#
# Usage: create-branch.sh <ticket-id>
#   ticket-id: 1234 (LIS project), any issue key such as BNB-1234 or RDR-1234,
#              or a full Jira browse URL
#
# Requires: curl, python3, git (fzf and wt optional)
# Required env vars:
#   JIRA_USER   your Atlassian account email
#   JIRA_TOKEN  your Atlassian API token
#               (https://id.atlassian.com/manage-profile/security/api-tokens)

BASE_URL="https://tea-ebook.atlassian.net"
DEFAULT_PROJECT="LIS"
TYPES="feature bugfix hotfix refacto misc"

# Print the issue key (PROJECT-1234) for a ticket id, a key or a browse URL.
# A bare number is a ticket of the default project.
extract_key() {
  local input="$1" key
  input=$(echo "$input" | sed -E 's|^.*atlassian\.net/browse/||; s|[?#].*$||')
  key=$(echo "$input" | grep -xiE '[a-z][a-z0-9_]*-[0-9]+')
  if [ -n "$key" ]; then
    echo "$key" | tr '[:lower:]' '[:upper:]'
    return 0
  fi
  if echo "$input" | grep -qE '^[0-9]+$'; then
    echo "${DEFAULT_PROJECT}-${input}"
    return 0
  fi
  return 1
}

# Ask for the branch type. $1 is the default type (can be empty).
pick_type() {
  local default="$1" t
  if command -v fzf &>/dev/null; then
    # fzf selects the first line, so put the default first
    {
      [ -n "$default" ] && echo "$default"
      echo "$TYPES" | tr ' ' '\n' | grep -vxF "$default"
    } | fzf --prompt="Branch type: " --height=7
  else
    while true; do
      read -r -e -p "Branch type (${TYPES// /, }): " -i "$default" t
      if echo " $TYPES " | grep -qF " $t "; then
        echo "$t"
        return
      fi
      echo "Unknown branch type: $t" >&2
    done
  fi
}

if [ -z "$1" ]; then
  echo "Usage: $(basename "$0") <ticket-id>" >&2
  exit 1
fi

ISSUE_KEY=$(extract_key "$1")
if [ -z "$ISSUE_KEY" ]; then
  echo "Error: invalid ticket id: $1" >&2
  exit 1
fi

if [ -z "$JIRA_USER" ] || [ -z "$JIRA_TOKEN" ]; then
  echo "Error: JIRA_USER and JIRA_TOKEN must be set" >&2
  echo "Create a token at https://id.atlassian.com/manage-profile/security/api-tokens" >&2
  exit 1
fi

# Jira answers 404 for unauthenticated issue requests, so check the credentials first
MYSELF=$(curl -s -w "\n%{http_code}" -u "${JIRA_USER}:${JIRA_TOKEN}" "${BASE_URL}/rest/api/3/myself")
AUTH_STATUS=$(echo "$MYSELF" | tail -n1)
MY_ACCOUNT_ID=$(echo "$MYSELF" | sed '$d' | python3 -c "import sys,json; print(json.load(sys.stdin)['accountId'])" 2>/dev/null)
if [ "$AUTH_STATUS" != "200" ]; then
  echo "Error: Jira authentication failed (HTTP ${AUTH_STATUS}); check JIRA_USER and JIRA_TOKEN" >&2
  echo "Create a new token at https://id.atlassian.com/manage-profile/security/api-tokens" >&2
  exit 1
fi

RESPONSE=$(curl -s -u "${JIRA_USER}:${JIRA_TOKEN}" \
  "${BASE_URL}/rest/api/3/issue/${ISSUE_KEY}?fields=summary,labels,issuetype,assignee,status")

TITLE=$(echo "$RESPONSE" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d['fields']['summary'])" 2>/dev/null)

if [ -z "$TITLE" ]; then
  echo "Error: could not retrieve title for ${ISSUE_KEY}" >&2
  echo "$RESPONSE" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('errorMessages',d))" 2>/dev/null >&2
  exit 1
fi

LABELS=$(echo "$RESPONSE" | python3 -c "import sys,json; d=json.load(sys.stdin); print(' '.join(d['fields'].get('labels', [])))" 2>/dev/null)
ISSUETYPE=$(echo "$RESPONSE" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d['fields']['issuetype']['name'])" 2>/dev/null)

# Show the ticket before the type and folder prompts
echo "${ISSUE_KEY}: ${TITLE}"
echo "  Issue type: ${ISSUETYPE:-none}, labels: ${LABELS:-none}"

# Default type: 1. labels take priority
TYPE=""
LABELS=$(echo "$LABELS" | tr '[:upper:]' '[:lower:]')
for t in $TYPES; do
  if echo "$LABELS" | grep -qw "$t"; then
    TYPE="$t"
    break
  fi
done

# 2. Fall back to issue type mapping
if [ -z "$TYPE" ]; then
  case "$(echo "$ISSUETYPE" | tr '[:upper:]' '[:lower:]')" in
    bug) TYPE="bugfix" ;;
    story | "new feature" | improvement | epic) TYPE="feature" ;;
    hotfix) TYPE="hotfix" ;;
    refactor | refactoring) TYPE="refacto" ;;
    task | sub-task*) TYPE="misc" ;;
  esac
fi

TYPE=$(pick_type "$TYPE")
[ -z "$TYPE" ] && exit 1

# Slugify: drop text in parentheses, transliterate accents (é -> e),
# keep only [a-z0-9], collapse dashes, cap the length
SLUG=$(TITLE="$TITLE" python3 -c '
import os, re, unicodedata
s = re.sub(r"\([^)]*\)", "", os.environ["TITLE"])
s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
print(s[:60].rstrip("-"))
')
BRANCH="${TYPE}/${ISSUE_KEY}"
[ -n "$SLUG" ] && BRANCH="${BRANCH}-${SLUG}"

if ! git check-ref-format --branch "$BRANCH" &>/dev/null; then
  echo "Error: invalid branch name: $BRANCH" >&2
  exit 1
fi

WORKTREE=""
if command -v wt &>/dev/null; then
  if git show-ref --verify --quiet "refs/heads/$BRANCH"; then
    echo "Error: branch $BRANCH already exists" >&2
    exit 1
  fi
  read -r -e -p "Worktree folder: " -i "$ISSUE_KEY" FOLDER
  [ -z "$FOLDER" ] && exit 1
  # The first entry of the list is the main worktree
  MAIN_WORKTREE=$(git worktree list --porcelain | sed -n '1s/^worktree //p')
  WORKTREE="$(dirname "$MAIN_WORKTREE")/worktrees/$FOLDER"
  # Start from the current commit (@), as git checkout -b does. The wt default is
  # the default branch.
  wt switch --create "$BRANCH" --base @ --path "$WORKTREE" --no-cd || exit 1
else
  git checkout -b "$BRANCH" || exit 1
fi

# Save the summary as the branch description, for example for a column of wt list
git config "branch.${BRANCH}.description" "$TITLE" ||
  echo "Warning: could not save the description of $BRANCH" >&2

# Exit. With wt, first show how to go to the new worktree.
finish() {
  [ -n "$WORKTREE" ] && echo "Worktree ready, go to it with: wt switch $BRANCH"
  exit 0
}

# Offer to take the ticket: assign it to me and move it to "In progress"
ASSIGNEE_ID=$(echo "$RESPONSE" | python3 -c "import sys,json; a=json.load(sys.stdin)['fields'].get('assignee'); print(a['accountId'] if a else '')" 2>/dev/null)
ASSIGNEE_NAME=$(echo "$RESPONSE" | python3 -c "import sys,json; a=json.load(sys.stdin)['fields'].get('assignee'); print(a.get('displayName', '') if a else '')" 2>/dev/null)
STATUS=$(echo "$RESPONSE" | python3 -c "import sys,json; print(json.load(sys.stdin)['fields']['status']['name'])" 2>/dev/null)
STATUS_LC=$(echo "$STATUS" | tr '[:upper:]' '[:lower:]')
IN_PROGRESS_NAMES="in progress|en cours"

if [ "$ASSIGNEE_ID" = "$MY_ACCOUNT_ID" ] && echo "$STATUS_LC" | grep -qxE "$IN_PROGRESS_NAMES"; then
  finish
fi
[ -r /dev/tty ] || finish

read -r -p "Assign ${ISSUE_KEY} to you and mark it as in progress (now: ${STATUS})? [Y/n] " ANSWER </dev/tty
case "$ANSWER" in
  "" | [yY]*) ;;
  *) finish ;;
esac

# The ticket is assigned to another person: ask before taking it from them
ASSIGN=1
if [ "$ASSIGNEE_ID" = "$MY_ACCOUNT_ID" ]; then
  ASSIGN=0
elif [ -n "$ASSIGNEE_ID" ]; then
  read -r -p "${ISSUE_KEY} is assigned to ${ASSIGNEE_NAME:-another person}. [o]verride, [d]on't assign, [C]ancel? " ANSWER </dev/tty
  case "$ANSWER" in
    [oO]*) ;;
    [dD]*) ASSIGN=0 ;;
    *) finish ;;
  esac
fi

if [ "$ASSIGN" = 1 ]; then
  CODE=$(curl -s -o /dev/null -w "%{http_code}" -u "${JIRA_USER}:${JIRA_TOKEN}" -X PUT \
    -H "Content-Type: application/json" -d "{\"accountId\":\"${MY_ACCOUNT_ID}\"}" \
    "${BASE_URL}/rest/api/3/issue/${ISSUE_KEY}/assignee")
  if [ "$CODE" = "204" ]; then
    echo "Assigned ${ISSUE_KEY} to you"
  else
    echo "Error: could not assign ${ISSUE_KEY} (HTTP ${CODE})" >&2
  fi
fi

if ! echo "$STATUS_LC" | grep -qxE "$IN_PROGRESS_NAMES"; then
  TRANSITION_ID=$(curl -s -u "${JIRA_USER}:${JIRA_TOKEN}" "${BASE_URL}/rest/api/3/issue/${ISSUE_KEY}/transitions" |
    python3 -c "
import sys, json, re
for t in json.load(sys.stdin).get('transitions', []):
    if re.fullmatch(r'$IN_PROGRESS_NAMES', t['to']['name'].lower()):
        print(t['id'])
        break
" 2>/dev/null)
  if [ -z "$TRANSITION_ID" ]; then
    echo "Error: no transition to \"In progress\" from \"${STATUS}\" for ${ISSUE_KEY}" >&2
    finish
  fi
  CODE=$(curl -s -o /dev/null -w "%{http_code}" -u "${JIRA_USER}:${JIRA_TOKEN}" -X POST \
    -H "Content-Type: application/json" -d "{\"transition\":{\"id\":\"${TRANSITION_ID}\"}}" \
    "${BASE_URL}/rest/api/3/issue/${ISSUE_KEY}/transitions")
  if [ "$CODE" = "204" ]; then
    echo "Moved ${ISSUE_KEY} to in progress"
  else
    echo "Error: could not move ${ISSUE_KEY} to in progress (HTTP ${CODE})" >&2
  fi
fi
finish

#!/usr/bin/env python3
"""Propose to delete the local git branches that are merged into the base branch.

Usage:
  delete_merged_branches.py [-y] [-n] [--no-gh] [--no-jira] [BASE]

  BASE      branch to compare with (default: origin/HEAD, origin/main, main)
  -y, --yes delete the merged branches without asking. Branches that are
            not found merged (upstream gone) or have no commit yet are kept.
  -n        do not fetch origin first
  --no-gh   do not ask GitHub for merged pull requests
  --no-jira do not offer to move the Jira tickets to "To Accept"

A branch is merged if one of these is true:
  - the base branch contains it (merge commit or fast-forward),
  - the base branch has all its commits (rebase merge),
  - one commit of the base branch has its full diff (squash merge),
  - a merged GitHub pull request has this branch as head, and the local
    branch has no commit that is not in the pull request.
The GitHub check needs the `gh` CLI, logged in. It finds squash merges that
git alone cannot see, for example when the base branch changed the same lines
later. It is skipped when gh is not available.

Branches whose upstream was deleted on the remote, but that are not found
merged, are also proposed, with "no" as the default answer. So are the branches
that have no commit yet, for example a branch that you just created.

A branch checked out in another worktree is deleted with its worktree. If wtp
is installed and manages the worktree, `wtp remove` removes it, else
`git worktree remove`.

A branch gets a warning, and "no" as the default answer, if it has commits
that are not pushed, or if its worktree has uncommitted changes. -y keeps it.
If you answer yes, the worktree is removed with its changes (--force).

After a branch is deleted, if its name has a Jira issue key (LIS-1234), the
ticket is assigned to you, and its status is "In Progress" or "Code Review",
the script offers to move the ticket to "To Accept". It asks also with -y.
It does not ask for a branch that has no commit yet.
This step is skipped when JIRA_USER or JIRA_TOKEN is not set:
  JIRA_USER   your Atlassian account email
  JIRA_TOKEN  your Atlassian API token
              (https://id.atlassian.com/manage-profile/security/api-tokens)

The output has colors when it goes to a terminal:
  NO_COLOR=1  do not use colors
  NERD_FONT=1 add Nerd Font icons (your terminal font must be a Nerd Font)
"""

import base64
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

PROTECTED = {"main", "master", "develop"}
GH_PR_LIMIT = 500
NO_COMMIT = "no commit yet"
SEP = "\x1f"

JIRA_URL = "https://tea-ebook.atlassian.net"
# Status ids are the same in all the projects of the site, and do not depend
# on the language of the user, as the names do
TO_ACCEPT = "10524"
BEFORE_TO_ACCEPT = {"3", "10589"}  # In Progress, Code Review
ISSUE_KEY = re.compile(r"(?<![A-Za-z0-9])([A-Z][A-Z0-9_]*-[0-9]+)(?![0-9])")

COLOR = (
    sys.stdout.isatty()
    and not os.environ.get("NO_COLOR")
    and os.environ.get("TERM") != "dumb"
)
ICONS = os.environ.get("NERD_FONT") == "1"
# Most Nerd Font icons are drawn wider than one cell: add two spaces after them
ICON_WIDTH = 3 if ICONS else 0
BOLD, DIM, RED, GREEN, YELLOW, BLUE, CYAN = "1", "2", "31", "32", "33", "34", "36"
ICON = {
    "fetch": "",  # nf-fa-cloud_download
    "branch": "",  # nf-dev-git_branch
    "merged": "",  # nf-dev-git_merge
    "pr": "",  # nf-oct-git_pull_request
    "warn": "",  # nf-fa-warning
    "worktree": "",  # nf-fa-folder
    "ask": "",  # nf-fa-question_circle
    "deleted": "",  # nf-fa-trash
    "kept": "",  # nf-fa-minus_circle
    "jira": "",  # nf-dev-jira
    "ok": "",  # nf-fa-check
}


def style(text, *codes):
    if not COLOR or not codes:
        return text
    return f"\033[{';'.join(codes)}m{text}\033[0m"


def icon(name, *codes):
    """Return the icon and a space, or an empty string without icons."""
    return style(ICON[name], *codes) + "  " if ICONS else ""


def warn(message):
    print(
        f"{icon('warn', YELLOW)}{style('Warning:', YELLOW)} {message}", file=sys.stderr
    )


def git(*args, check=True):
    proc = subprocess.run(["git", *args], capture_output=True, text=True)
    if check and proc.returncode != 0:
        sys.exit(proc.stderr.strip() or f"Error: git {' '.join(args)} failed")
    return proc


def git_ok(*args):
    return git(*args, check=False).returncode == 0


def parse_args(argv):
    fetch, use_gh, use_jira, yes, rest = True, True, True, False, []
    for arg in argv:
        if arg in ("-h", "--help"):
            print(__doc__.strip())
            sys.exit(0)
        elif arg in ("-y", "--yes"):
            yes = True
        elif arg == "-n":
            fetch = False
        elif arg == "--no-gh":
            use_gh = False
        elif arg == "--no-jira":
            use_jira = False
        elif arg.startswith("-"):
            sys.exit(f"Error: unknown option: {arg}")
        else:
            rest.append(arg)
    if len(rest) > 1:
        sys.exit("Error: too many arguments")
    return fetch, use_gh, use_jira, yes, rest[0] if rest else ""


def find_base(base):
    candidates = [base] if base else []
    if not base:
        head = git("symbolic-ref", "--short", "refs/remotes/origin/HEAD", check=False)
        if head.returncode == 0:
            candidates.append(head.stdout.strip())
        candidates += ["origin/main", "origin/master", "main", "master"]
    for b in candidates:
        if git_ok("rev-parse", "--verify", "--quiet", f"{b}^{{commit}}"):
            return b
    sys.exit(f"Error: base branch not found: {base or 'origin/main'}")


def worktrees():
    """Return {branch: folder}, the main worktree and the current worktree."""
    by_branch, main, folder = {}, None, None
    for line in git("worktree", "list", "--porcelain").stdout.splitlines():
        key, _, value = line.partition(" ")
        if key == "worktree":
            folder = value
            main = main or value
        elif key == "branch":
            by_branch[value.removeprefix("refs/heads/")] = folder
    current = git("rev-parse", "--show-toplevel", check=False).stdout.strip()
    return by_branch, main, current


def has_remote():
    return bool(git("remote", check=False).stdout.strip())


def warnings(branch, track, folder, remote):
    """Return the warnings of the branch: unpushed commits, uncommitted changes."""
    found = []
    if remote and track != "[gone]":
        ahead = re.search(r"ahead (\d+)", track)
        if ahead:
            count = int(ahead.group(1))
        elif not git_ok("rev-parse", "--verify", "--quiet", f"{branch}@{{upstream}}"):
            # Never pushed: count the commits that are on no remote branch
            proc = git("rev-list", "--count", branch, "--not", "--remotes", check=False)
            count = int(proc.stdout.strip() or 0)
        else:
            count = 0
        if count:
            found.append(f"{count} unpushed commit" + ("s" if count > 1 else ""))
    if folder and git("-C", folder, "status", "--porcelain", check=False).stdout:
        found.append("uncommitted changes")
    return found


def start_merged_prs():
    """Start to get the merged GitHub pull requests, in the background.

    Return the gh process, or None when gh is missing.
    """
    if not shutil.which("gh"):
        return None
    try:
        return subprocess.Popen(
            [
                "gh",
                "pr",
                "list",
                "--state",
                "merged",
                "--limit",
                str(GH_PR_LIMIT),
                "--json",
                "number,headRefName,headRefOid,baseRefName",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            text=True,
        )
    except OSError:
        return None


def merged_prs(proc):
    """Return {head branch: [pull requests]} of the merged GitHub pull requests.

    Best effort: an empty dict when gh is missing, not logged in, or when the
    repo is not on GitHub.
    """
    if proc is None:
        return {}
    try:
        out, _ = proc.communicate(timeout=30)
        prs = json.loads(out) if proc.returncode == 0 else []
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        return {}
    except json.JSONDecodeError:
        return {}
    by_head = {}
    for pr in prs:
        by_head.setdefault(pr["headRefName"], []).append(pr)
    return by_head


def has_no_commit(branch, base):
    """Return True if a branch that base contains never got a commit of its own.

    The reflog must show no commit made on the branch, and the branch must point
    to a commit of the first-parent line of base. A branch that was only checked
    out from the remote also has no commit in its reflog, but after a merge
    commit it is not on this line. Without a reflog, return False.
    """
    log = git(
        "reflog", "show", "--format=%gs", f"refs/heads/{branch}", "--", check=False
    ).stdout.splitlines()
    if not log or any(
        line.startswith(("commit", "cherry-pick", "revert", "am:")) for line in log
    ):
        return False
    tip = git("rev-parse", f"refs/heads/{branch}").stdout.strip()
    newer = git(
        "rev-list", "--first-parent", "--parents", f"{tip}..{base}"
    ).stdout.splitlines()
    # The first parent of the oldest newer commit is the branch, if it is on the line
    return not newer or newer[-1].split()[1:2] == [tip]


def git_merge_kind(branch, base):
    """Return how git sees the branch merged into base, or None."""
    if git_ok("merge-base", "--is-ancestor", branch, base):
        return NO_COMMIT if has_no_commit(branch, base) else "merged"
    cherry = git("cherry", base, branch).stdout.splitlines()
    if not any(line.startswith("+") for line in cherry):
        return "rebase merged"
    # Make one commit with the full diff of the branch, and look for it in base
    mb = git("merge-base", base, branch, check=False).stdout.strip()
    if not mb:
        return None
    squash = git(
        "commit-tree", f"{branch}^{{tree}}", "-p", mb, "-m", "squash"
    ).stdout.strip()
    if any(
        line.startswith("-") for line in git("cherry", base, squash).stdout.splitlines()
    ):
        return "squash merged"
    return None


def pr_merge_kind(branch, prs):
    """Return the merged pull request of the branch, if the local branch has no newer commit."""
    for pr in prs.get(branch, []):
        oid = pr["headRefOid"]
        # The commit can be missing locally if the branch was pushed from elsewhere
        if git_ok("merge-base", "--is-ancestor", branch, oid):
            return f"PR #{pr['number']} merged into {pr['baseRefName']}"
    return None


def candidates(base, prs):
    by_worktree, main_wt, current_wt = worktrees()
    remote = has_remote()
    skip = PROTECTED | {base.removeprefix("origin/")}
    fmt = SEP.join(
        [
            "%(refname:short)",
            "%(upstream:track)",
            "%(committerdate:relative)",
            "%(contents:subject)",
        ]
    )
    refs = git(
        "for-each-ref", "--sort=committerdate", f"--format={fmt}", "refs/heads"
    ).stdout
    todo = []
    for line in refs.splitlines():
        branch, track, date, subject = line.split(SEP, 3)
        folder = by_worktree.get(branch)
        if branch in skip or (folder and folder in (main_wt, current_wt)):
            continue
        todo.append((branch, track, date, subject, folder))
    if not todo:
        return []
    count = f"{len(todo)} branch" + ("es" if len(todo) > 1 else "")
    print(f"{icon('branch', BLUE)}{style(f'Checking {count}...', DIM)}")
    # git cherry is slow in a big repo: check the branches in parallel
    with ThreadPoolExecutor(max_workers=os.cpu_count() or 4) as pool:
        kinds = list(pool.map(lambda t: git_merge_kind(t[0], base), todo))
    found = []
    for (branch, track, date, subject, folder), kind in zip(todo, kinds, strict=True):
        if kind == NO_COMMIT:
            reason = pr_merge_kind(branch, prs) or kind
        else:
            reason = kind or pr_merge_kind(branch, prs)
        merged = bool(reason) and reason != NO_COMMIT
        if not reason:
            if track != "[gone]":
                continue
            reason = "upstream gone, NOT merged"
        warns = warnings(branch, track, folder, remote)
        found.append(
            {
                "branch": branch,
                "date": date,
                "subject": subject,
                "reason": reason,
                "merged": merged,
                "warnings": warns,
                "default": merged and not warns,
                "worktree": folder,
                "dirty": "uncommitted changes" in warns,
            }
        )
    return found


def reason_text(c, with_icon=True):
    """Return the colored reason of the candidate, with an icon for its kind.

    Without the icon, the reason is in parentheses, with the warnings.
    """
    if not c["merged"]:
        kind, color = "warn", YELLOW
    else:
        kind = "pr" if c["reason"].startswith("PR") else "merged"
        color = GREEN
    if not with_icon:
        text = style(f"({c['reason']})", color)
        if c["warnings"]:
            text += " " + style(", ".join(c["warnings"]), YELLOW)
        return text
    return style(icon(kind) + c["reason"], color)


def show(found):
    """Print the candidates as aligned columns, cut to the terminal width."""
    width = shutil.get_terminal_size().columns
    w_branch = min(max(len(c["branch"]) for c in found), 40)
    w_reason = max(len(c["reason"]) for c in found) + ICON_WIDTH
    w_date = max(len(c["date"]) for c in found)
    for c in found:
        pad = " " * (w_reason - len(c["reason"]) - ICON_WIDTH)
        line = (
            f"  {style(c['branch'].ljust(w_branch), BOLD)}"
            f"  {reason_text(c)}{pad}"
            f"  {style(c['date'].ljust(w_date), DIM)}"
        )
        room = width - (2 + w_branch + 2 + w_reason + 2 + w_date + 2)
        subject = c["subject"]
        if len(subject) > room:
            subject = subject[: max(room - 1, 0)] + "…" if room > 1 else ""
        print(f"{line}  {subject}".rstrip())
        indent = f"  {' ' * w_branch}  "
        for w in c["warnings"]:
            print(f"{indent}{style(icon('warn') + w, YELLOW)}")
        if c["worktree"]:
            print(
                f"  {' ' * w_branch}  {style(icon('worktree') + c['worktree'], CYAN)}"
            )


def wtp_name(c):
    """Return the wtp name of the worktree of the candidate, or None.

    wtp knows a worktree by its folder relative to its base_dir, or by its
    branch. It does not know the worktrees made outside its base_dir.
    """
    if not shutil.which("wtp"):
        return None
    proc = subprocess.run(["wtp", "cd", c["branch"]], capture_output=True, text=True)
    path = proc.stdout.strip()
    if proc.returncode != 0 or not path:
        return None
    if os.path.realpath(path) != os.path.realpath(c["worktree"]):
        return None
    return c["branch"]


def remove_worktree(c):
    # git refuses to remove a worktree with submodules without --force, also
    # when it is clean. git status shows the changes in the submodules, so a
    # clean worktree loses nothing.
    has_submodules = os.path.exists(os.path.join(c["worktree"], ".gitmodules"))
    force = ["--force"] if c["dirty"] or has_submodules else []
    name = wtp_name(c)
    if name:
        return subprocess.run(
            ["wtp", "remove", *force, name], capture_output=True, text=True
        )
    return git("worktree", "remove", *force, c["worktree"], check=False)


def delete(c):
    if c["worktree"]:
        proc = remove_worktree(c)
        if proc.returncode != 0:
            print((proc.stderr or proc.stdout).strip(), file=sys.stderr)
            print(
                f"  {icon('kept', DIM)}Kept {style(c['branch'], BOLD)}", file=sys.stderr
            )
            return False
        print(
            f"  {icon('worktree', CYAN)}Removed worktree {style(c['worktree'], CYAN)}"
        )
    sha = git("rev-parse", "--short", c["branch"]).stdout.strip()
    git("branch", "-D", c["branch"])
    print(
        f"  {icon('deleted', RED)}Deleted branch {style(c['branch'], BOLD)}"
        f" {style(f'(was {sha})', DIM)}"
    )
    return True


def jira(method, path, body=None):
    auth = base64.b64encode(
        f"{os.environ['JIRA_USER']}:{os.environ['JIRA_TOKEN']}".encode()
    ).decode()
    req = urllib.request.Request(
        JIRA_URL + path,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={
            "Authorization": f"Basic {auth}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = resp.read()
            return json.loads(data) if data else None
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {path}: HTTP {e.code}") from None
    except (urllib.error.URLError, TimeoutError) as e:
        raise RuntimeError(f"{method} {path}: {e}") from None


class Tickets:
    """Offer to move the Jira ticket of a deleted branch to "To Accept"."""

    def __init__(self, enabled):
        self.enabled = enabled and bool(
            os.environ.get("JIRA_USER") and os.environ.get("JIRA_TOKEN")
        )
        self.me = None
        self.seen = set()

    def offer(self, branch):
        m = ISSUE_KEY.search(branch)
        if not self.enabled or not m or m.group(1) in self.seen:
            return
        key = m.group(1)
        self.seen.add(key)
        try:
            if self.me is None:
                self.me = jira("GET", "/rest/api/3/myself")["accountId"]
            fields = jira(
                "GET", f"/rest/api/3/issue/{key}?fields=summary,assignee,status"
            )["fields"]
            assignee = (fields.get("assignee") or {}).get("accountId")
            status = fields["status"]
            if assignee != self.me or status["id"] not in BEFORE_TO_ACCEPT:
                return
            transitions = jira("GET", f"/rest/api/3/issue/{key}/transitions")
            transition = next(
                (
                    t
                    for t in transitions.get("transitions", [])
                    if t["to"]["id"] == TO_ACCEPT
                ),
                None,
            )
            if not transition:
                warn(f"{key} cannot go to To Accept from {status['name']}")
                return
            status_name = style(f"({status['name']})", DIM)
            prompt = (
                f"  {icon('jira', BLUE)}Move {style(key, BOLD, BLUE)}"
                f' "{fields["summary"]}" {status_name}'
                f" to {style(transition['to']['name'], BOLD)}? {style('[Y/n]', DIM)} "
            )
            try:
                answer = input(prompt).strip().lower()
            except EOFError:
                print()
                return
            if answer and not answer.startswith("y"):
                return
            jira(
                "POST",
                f"/rest/api/3/issue/{key}/transitions",
                {"transition": {"id": transition["id"]}},
            )
            print(
                f"  {icon('ok', GREEN)}Moved {style(key, BOLD, BLUE)}"
                f" to {style(transition['to']['name'], GREEN)}"
            )
        except (RuntimeError, KeyError, TypeError) as e:
            warn(f"Jira: {e}")
            if self.me is None:
                self.enabled = False


def main():
    fetch, use_gh, use_jira, yes, base = parse_args(sys.argv[1:])
    tickets = Tickets(use_jira)
    git("rev-parse", "--git-dir")
    # gh asks GitHub, not the local repo: it can run during the fetch
    gh = start_merged_prs() if use_gh else None

    if fetch and git_ok("remote", "get-url", "origin"):
        print(f"{icon('fetch', BLUE)}{style('Fetching origin...', DIM)}")
        if not git_ok("fetch", "--prune", "--quiet", "origin"):
            warn("could not fetch origin")

    base = find_base(base)
    prs = merged_prs(gh)
    found = candidates(base, prs)
    if not found:
        print(f"{icon('ok', GREEN)}No merged branch in {style(base, BOLD)}")
        return

    count = f"{len(found)} branch" + ("es" if len(found) > 1 else "")
    print(
        f"{icon('branch', BLUE)}{style(count, BOLD)} to delete, base {style(base, BOLD)}"
    )
    show(found)
    print()
    if not yes:

        def key(k):
            return style(k, BOLD, CYAN)

        print(
            style("Answers: ", DIM) + f"{key('y')} = delete, {key('n')} = keep, "
            f"{key('q')} = quit"
        )

    deleted = 0
    for c in found:
        if yes and c["default"]:
            if delete(c):
                deleted += 1
                tickets.offer(c["branch"])
            continue
        if yes:
            print(
                f"  {icon('kept', DIM)}Kept {style(c['branch'], BOLD)} {reason_text(c, False)}"
            )
            continue
        hint = "[Y/n/q]" if c["default"] else "[y/N/q]"
        try:
            answer = (
                input(
                    f"{icon('ask', CYAN)}Delete {style(c['branch'], BOLD)}"
                    f" {reason_text(c, False)}? {style(hint, DIM)} "
                )
                .strip()
                .lower()
            )
        except EOFError:
            print()
            break
        answer = answer or ("y" if c["default"] else "n")
        if answer.startswith("y"):
            if delete(c):
                deleted += 1
                if c["reason"] != NO_COMMIT:
                    tickets.offer(c["branch"])
        elif answer.startswith("q"):
            break

    print()
    print(f"{icon('ok', GREEN)}Deleted {style(str(deleted), BOLD, GREEN)} of {count}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print()
        sys.exit(130)

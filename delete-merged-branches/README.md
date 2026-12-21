# delete-merged-branches

Propose to delete the local git branches that are merged into the main branch.

```sh
delete-merged-branches            # compare with origin/HEAD (or origin/main, main)
delete-merged-branches develop    # compare with another branch
delete-merged-branches -n         # do not fetch origin first
delete-merged-branches -y         # delete the merged branches without asking
delete-merged-branches --no-gh    # do not ask GitHub for merged pull requests
delete-merged-branches --no-jira  # do not offer to move the Jira tickets
```

1. The script runs `git fetch --prune origin`.
2. It shows the branches to delete, with the date and subject of their last commit.
3. It asks for each branch: `y` (delete), `n` (keep) or `q` (quit).
   With `-y` (`--yes`), it deletes all the branches whose default answer is yes, without asking. It keeps the other branches.

A branch is proposed if one of these is true. The script checks git first, then GitHub:

| Reason | Meaning | Default answer |
|---|---|---|
| `merged` | The base branch contains the branch (merge commit or fast-forward). | yes |
| `rebase merged` | The base branch has all the commits of the branch. | yes |
| `squash merged` | One commit of the base branch has the full diff of the branch. | yes |
| `PR #N merged into X` | A merged GitHub pull request has this branch as head, and the local branch has no commit that is not in the pull request. | yes |
| `no commit yet` | The base branch contains the branch, but the reflog (the local history of the branch) shows no commit on it. For example, you just created the branch. | no |
| `upstream gone, NOT merged` | The remote branch was deleted, but the script did not find the changes in the base branch. Look at the branch before you delete it. | no |

- The GitHub check uses the [`gh`](https://cli.github.com/) CLI (`gh pr list --state merged`, one request). It finds squash merges that git cannot see, for example when the pull request had conflicts or the base branch changed the same lines later. If `gh` is not installed or not logged in (`gh auth login`), the script uses git only.

If a branch has one of these warnings, the default answer is no, also for a merged branch:

- `N unpushed commits`: the branch has commits that are not on its upstream. If the branch has no upstream, the script counts the commits that are on no remote branch. The script does not do this check if the upstream was deleted.
- `uncommitted changes`: the worktree of the branch has modified or untracked files. If you answer `y`, the script removes the worktree with `--force`. You lose these changes.

## Jira tickets

After the script deletes a branch, it can move the Jira ticket of the branch to "To Accept". It asks first (`[Y/n]`), also with `-y`. It asks only if all of these are true:

- The branch name has an issue key, for example `feature/LIS-1234-reader-crashes` (any project: `LIS`, `BNB`, `RDR`...).
- The branch is not a `no commit yet` branch.
- The ticket is assigned to you.
- The ticket status is "In Progress" or "Code Review".

The script asks one time for each ticket, also if two branches have the same issue key. It compares status ids, not names, so it works for all languages of Jira.

This step needs the same env vars as [create-branch-from-jira](../create-branch-from-jira/). If they are not set, the script skips this step:

```sh
export JIRA_USER=you@vivlio.com
export JIRA_TOKEN=...   # https://id.atlassian.com/manage-profile/security/api-tokens
```

## Notes

- The script never proposes `main`, `master`, `develop`, the base branch, or a branch checked out in the current or the main worktree.
- If the branch is checked out in another worktree, the script removes the worktree first. If [`wtp`](https://github.com/satococoa/wtp) is installed and manages the worktree, the script uses `wtp remove`. Else it uses `git worktree remove`.
- git refuses to remove a worktree with submodules, also if the worktree is clean. For such a worktree, the script adds `--force`. `git status` shows the changes in the submodules, so the `uncommitted changes` warning includes them.
- The script deletes with `git branch -D`, because `git branch -d` refuses squash-merged branches. The script prints the last commit of each deleted branch (`Deleted branch x (was 1a2b3c4)`). To restore a branch: `git branch x 1a2b3c4`.
- If the output goes to a terminal, it has colors. To remove the colors, set `NO_COLOR=1`.
- To add [Nerd Font](https://www.nerdfonts.com/) icons to the output, set `NERD_FONT=1`. Your terminal font must be a Nerd Font.
- Requires `python3` and `git`. `gh` and `wtp` are optional.

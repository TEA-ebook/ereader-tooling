# create-branch-from-jira

Create and check out a git branch named after a Jira ticket.

```sh
export JIRA_USER=you@vivlio.com
export JIRA_TOKEN=...   # https://id.atlassian.com/manage-profile/security/api-tokens

# All three are the same ticket
create-branch-from-jira 1234
create-branch-from-jira LIS-1234
create-branch-from-jira https://tea-ebook.atlassian.net/browse/LIS-1234
# -> git checkout -b bugfix/LIS-1234-reader-crashes-on-open

# Tickets of other projects
create-branch-from-jira BNB-42
create-branch-from-jira https://tea-ebook.atlassian.net/browse/RDR-7
# -> git checkout -b feature/RDR-7-new-library-view
#    or, if wt is installed: a worktree in the folder RDR-7 on that branch
```

- Ticket id: a bare number is a `LIS` ticket. An issue key (`BNB-42`, `RDR-7`) or a browse URL can be of any Jira project. The script does not keep a list of projects.

- The script first shows the ticket key, summary, issue type and labels. Read them before you select the branch type and the worktree folder.

- If [`wt`](https://worktrunk.dev) (worktrunk) is installed, the script creates the branch in a new worktree. It does not check out the branch in the current worktree.
  - The script asks for the worktree folder name, because the branch name can be long. The default is the issue key (`LIS-1234`). The folder is in `../worktrees`, next to the main worktree. The script does not use the `worktree-path` of your worktrunk configuration.
  - The new branch starts from the current commit, not from the default branch.
  - At the end, the script shows the `wt switch <branch>` command. Use it to go to the worktree. To let `wt` change the folder of your shell, run `wt config shell install` once.

- Branch name: `<type>/<PROJECT>-<id>-<slug>`. The slug is the ticket summary in lower case. Text in parentheses is removed, accents are removed (`é` -> `e`), and other characters are replaced with `-`. The slug is 60 characters maximum. The script checks the final name with `git check-ref-format`.
- The script saves the ticket summary as the git description of the branch (`branch.<name>.description`). To show it in a column of `wt list`, add these lines to `~/.config/worktrunk/config.toml`:

  ```toml
  [list.custom-columns.Ticket]
  template = "{{ git.branch.description | lines | first }}"
  ```

- The type is one of `feature`, `bugfix`, `hotfix`, `refacto`, `misc`. You always select the type with `fzf` (or a prompt if `fzf` is not installed). The script finds the default type in this order:
  1. A ticket label with the same name as the type.
  2. The issue type:

     | Issue type | Branch type |
     |---|---|
     | Bug | `bugfix` |
     | Story, New Feature, Improvement, Epic | `feature` |
     | Hotfix | `hotfix` |
     | Refactor, Refactoring | `refacto` |
     | Task, Sub-task | `misc` |

  3. If there is no match, there is no default.
- After the branch is created, the script asks if you want to take the ticket (`[Y/n]`). If you answer yes, it assigns the ticket to you and moves it to "En cours" (In progress). The script does not ask if the ticket is already yours and in progress.
  - If the ticket is assigned to another person, the script shows the name and asks what to do:
    - `o` (override): assign the ticket to you and move it to "En cours".
    - `d` (don't assign): keep the current assignee and move the ticket to "En cours".
    - `c` (cancel, the default): do not change the ticket.
- Requires `curl`, `python3` and `git`. `fzf` and `wt` are optional.
- The script checks your credentials first, because Jira returns 404 (not 401) for unauthenticated issue requests.

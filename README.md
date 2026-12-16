# ereader-tooling
Aims to regroup useful personal tooling to share with e-reader team

## Install

Install [uv](https://docs.astral.sh/uv/) first. Then install the tools into a folder in your `PATH`. Each tool has the name of its tool folder (for example `poll` runs `poll/poll_ci.py`):

```sh
./setup.sh           # install in ~/.local/bin
./setup.sh ~/bin     # install in another folder
./setup.sh -u        # remove the tools
```

The script runs `uv sync` to make the repo virtual environment (`.venv`) from `pyproject.toml` and `uv.lock`. Each shell tool is a symlink. Each Python tool is a small wrapper script that runs the tool with `.venv`. Thus a Python tool works in a folder that has its own virtual environment.

The script does not overwrite an existing file that is not one of its symlinks or wrappers. Run the script again after you add a tool or a dependency.

## Contribute

There is no CI. Install the [pre-commit](https://pre-commit.com/) hooks once per clone. They check and format the shell scripts (shellcheck, shfmt) and the Python scripts (ruff). They also check that each commit message follows [Conventional Commits](https://www.conventionalcommits.org/), with the tool folder as scope, for example `fix(poll): open the log picker on failure`:

```sh
pre-commit install
pre-commit run --all-files   # check every file
```

## Tools

- [sn_switcher](sn_switcher/) - Switch the device serial number in `~/qboo/private/prod/sn` from a list of named serials.
- [userconf_switcher](userconf_switcher/) - Copy a `user.conf*` file from a list to `~/qboo/mnt/fat/user.conf`.
- [poll](poll/) - Poll an Azure DevOps pipeline build until it completes.
- [qt_doc_version_switcher](qt_doc_version_switcher/) - Userscript that redirects doc.qt.io pages to your preferred Qt version (6.8 by default) and adds a floating version switcher.
- [github_headers_first](github_headers_first/) - Userscript that shows each C/C++ header before its source file in GitHub pull request and commit diffs.
- [jira_log_bucket](jira_log_bucket/) - Log time on a Jira ticket and decrement the remaining estimate of a bucket ticket.
- [create-branch-from-jira](create-branch-from-jira/) - Create and check out a git branch named after a Jira ticket (`<type>/<PROJECT>-<id>-<summary>`).
- [open-jira-ticket](open-jira-ticket/) - Open a Jira ticket of any project (`1234`, `LIS-1234`, `BNB-42`, browse URL) from the selected text or a prompt. Bind it to a keyboard shortcut.
- [delete-merged-branches](delete-merged-branches/) - Propose to delete the local branches (and their worktrees) that are merged into `main`, also after a squash or rebase merge.
- [azure-artifact](azure-artifact/) - List the artifacts of an Azure DevOps pipeline run and download only the files you select.

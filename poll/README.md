# poll

Polls an Azure DevOps pipeline build until it completes, then reports the result (and speaks it with `espeak-ng` if installed).

```sh
poll            # latest build for the current git branch
poll my-branch  # latest build for a branch (push builds, then PR builds)
poll 12345      # a build ID
poll -C ~/qboo  # use another repo for branch/commit lookups
poll -l         # browse task logs (fzf or menu) when the build completes
```

The status shows the URL of the build in Azure DevOps, so you can open it in a browser. While the build runs, type `l` + Enter to browse task logs. Failing task log tails are printed automatically. If `gh` is authenticated, the script also flags a conflicting or stale pull request.

In a terminal, the script reports its activity with [OSC 7501](https://www.superlogical.com/rex/docs/build/program-status) escape sequences. Rex shows the state of the build, the number of completed jobs and the progress. Other terminals ignore the sequences. The final state is `done` if the exit code is `0`, `error` if the build fails or is canceled, and `idle` if you press Ctrl-C.

Requires Python 3 with `requests` (`setup.sh` installs it in the repo virtual environment), `git`, and these env vars:

| Variable            | Description                                                  |
| ------------------- | ------------------------------------------------------------ |
| `AZURE_ORG`         | Organisation name (required)                                 |
| `AZURE_PROJECT`     | Project name (required)                                      |
| `AZURE_PAT`         | Personal Access Token with *Build (read)* scope (required)   |
| `AZURE_PIPELINE_ID` | Pipeline definition ID, narrows searches                     |
| `POLL_INTERVAL`     | Seconds between polls (default: 30)                          |
| `LOG_TAIL`          | Lines shown per failing task (default: 80)                   |
| `NEW_BUILD_TIMEOUT` | Seconds to wait for a build of the local HEAD (default: 60)  |

Exit code: `0` succeeded or partially succeeded, `1` failed, `2` canceled, `3` other.

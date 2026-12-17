# azure-artifact

List the artifacts of an Azure DevOps pipeline run and download them.

A build artifact can be a full `deploy/images` folder (8 GB and more). The script shows the files in the artifact and downloads only the files that you select. It does not download the full zip.

```sh
azure-artifact                    # select a run, an artifact, then the files
azure-artifact --latest           # use the newest run
azure-artifact -b main            # show only the runs of a branch or tag
azure-artifact -p Master          # use another pipeline (name or id, default: Firmware)
azure-artifact --list             # list the recent runs
azure-artifact -r 126413 --list   # list the artifacts of a run
azure-artifact -r 126413 -a qboo-image-vivlio-one.mender --list            # list the files
azure-artifact -r 126413 -a qboo-image-vivlio-one.mender -f data.ext4      # download one file
azure-artifact -r 126413 -a qboo-image-vivlio-one.mender -f '*' -o out/    # download all files into out/
azure-artifact -r 126413 -a qboo-image-vivlio-one.mender --zip             # download the full zip
```

If [`fzf`](https://github.com/junegunn/fzf) is installed, the script uses it to select the run, the artifact and the files. In the file list, push Tab to select a file and Ctrl-A to select all the files. Without `fzf`, the script shows a numbered menu. To select files, type numbers and ranges (`1,3-5`), or `*` for all the files. `-f` is repeatable. Without a terminal, the script takes the first run and the first artifact, and you must give the files with `-f`.

The script writes each file into the output folder (default: `.`) with the name of the file only. It writes to `<name>.part` first, and renames the file when the download is complete. If a file exists, the script asks before the first download: `o` (overwrite), `r` (rename) or `c` (cancel, do not download this file). For rename, type a new name, or push Enter to use `<name>-1`. Without a terminal, the script stops with an error if a file exists. Some artifacts are not containers (for example pipeline artifacts). For these artifacts, the script can only download the full zip.

## SDK toolchains

The `Firmware` pipeline does not build the SDK. The `SDK` pipeline builds it, with one artifact for each device: `sdk-vivlio-one`, `sdk-vivlio-mt8113`, `sdk-vivlio-sun8iw15p1` and `sdk-vivlio-imx6sl`. The toolchain installer is the `.sh` file in the artifact (about 1.5 GiB).

```sh
azure-artifact -p SDK --list                        # list the SDK runs
azure-artifact -p SDK                               # select a run, a device artifact, then the .sh file
azure-artifact -p SDK --latest -a sdk-vivlio-one    # use the newest run, then select the .sh file
```

A run of the `SDK` pipeline does not always build all the devices. If the run has no artifact for your device, the script stops with an error and shows the artifacts of the run. In this case, select an older run.

## Configuration

Run `az login` once. The script gets its token from the Azure CLI session.

The `tea-ebook` organization is in another Entra tenant than the Vivlio accounts. The script asks `az` for a token in the tenant of the organization. If `az` has no session in that tenant, the script shows the command to run, for example `az login --tenant 8c7da6f6-3293-4d33-9f88-2c5424d800f7`. If the error continues, open the organization once in a browser to sign in.

The script uses the organization and the project of `az devops configure --defaults`. If they are not set, it uses the `tea-ebook` organization and the `Qboo` project.

Requires Python 3 (standard library only) and the Azure CLI (`az`). `fzf` is optional.

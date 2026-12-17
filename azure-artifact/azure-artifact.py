#!/usr/bin/env python3
"""Lists the artifacts of an Azure DevOps pipeline run and downloads them.

Build artifacts here are whole `deploy/images` directories (8 GB and more), so
this browses the files inside an artifact and downloads only the ones you pick,
instead of pulling the complete zip.

Interactive use (pick a run, an artifact, then the files):

    azure-artifact
    azure-artifact -p SDK --latest -a sdk-vivlio-one  # SDK toolchain

Non-interactive use:

    azure-artifact --list                          # recent runs
    azure-artifact --run-id 126413 --list          # artifacts of a run
    azure-artifact --run-id 126413 -a qboo-image-vivlio-one.mender --list
    azure-artifact -r 126413 -a qboo-image-vivlio-one.mender -f data.ext4

Authentication uses the Azure CLI session. The organization can be in another
Entra tenant than your default `az login`: the script asks `az` for a token in
the tenant of the organization, and prints the `az login --tenant <id>` command
to run once when `az` has no session there. The organization and project come
from `az devops configure --defaults`, else are tea-ebook and Qboo.

Requires Python 3 (standard library only) and the Azure CLI (`az`). `fzf` is
optional: without it, the choices are a numbered menu.
"""

import argparse
import functools
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import zlib

# Fixed application id of Azure DevOps, used to ask the CLI for a token.
ADO_RESOURCE = "499b84ac-1321-427f-aa17-267ca6975798"
DEFAULT_ORG = "https://dev.azure.com/tea-ebook"
DEFAULT_PROJECT = "Qboo"
DEFAULT_PIPELINE = "Firmware"
CHUNK = 1 << 20


def fail(msg):
    sys.exit(f"error: {msg}")


def human(size):
    size = float(size)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if size < 1024 or unit == "TiB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024


# --------------------------------------------------------------------------- #
# Azure DevOps access
# --------------------------------------------------------------------------- #


def az_defaults():
    """Reads the organization and project set by `az devops configure`."""
    org, project = DEFAULT_ORG, DEFAULT_PROJECT
    try:
        out = subprocess.run(
            ["az", "devops", "configure", "-l"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        out = ""
    for line in out.splitlines():
        key, _, value = (part.strip() for part in line.partition("="))
        if key == "organization" and value:
            org = value
        elif key == "project" and value:
            project = value
    return org.rstrip("/"), project


@functools.cache
def org_tenant(org):
    """Returns the Entra tenant id of the organization, or None.

    Azure DevOps sends it in the `x-vss-resourcetenant` header, also on the
    error answer to a request without credentials.
    """
    req = urllib.request.Request(f"{org}/_apis/connectionData", method="HEAD")
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            headers = response.headers
    except urllib.error.HTTPError as exc:
        headers = exc.headers
    except OSError:
        return None
    tenant = headers.get("x-vss-resourcetenant", "")
    # An all-zero id means that the organization is not in a tenant.
    return tenant if tenant.strip("0-") else None


def login_hint(org):
    tenant = org_tenant(org)
    return f"az login --tenant {tenant}" if tenant else "az login"


@functools.cache
def auth_header(org):
    command = ["az", "account", "get-access-token", "--resource", ADO_RESOURCE]
    if org_tenant(org):
        command += ["--tenant", org_tenant(org)]
    command += ["--query", "accessToken", "-o", "tsv"]
    try:
        token = subprocess.run(
            command, capture_output=True, text=True, check=True
        ).stdout.strip()
    except FileNotFoundError:
        fail("`az` not found. Install the Azure CLI.")
    except subprocess.CalledProcessError as exc:
        reason = (exc.stderr.strip().splitlines() or ["unknown error"])[0]
        fail(f"`az` gives no token for {org} ({reason})\nRun: {login_hint(org)}")
    return f"Bearer {token}"


def http_error_message(exc):
    """Returns the short reason of an HTTP error: no JSON or HTML dump."""
    body = exc.read()[:4096].decode("utf-8", "replace").strip()
    try:
        return json.loads(body)["message"]
    except (ValueError, KeyError, TypeError):
        pass
    title = re.search(r"<title>(.*?)</title>", body, re.I | re.S)
    if title:
        return " ".join(title.group(1).split())
    return (body.splitlines() or [exc.reason])[0][:200]


def request(org, url, params=None):
    if params:
        sep = "&" if "?" in url else "?"
        url = f"{url}{sep}{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"Authorization": auth_header(org)})
    try:
        return urllib.request.urlopen(req)
    except urllib.error.HTTPError as exc:
        message = f"HTTP {exc.code} on {url.split('?')[0]}: {http_error_message(exc)}"
        if exc.code in (401, 403):
            message += (
                f"\nYour `az` session has no access to {org}. Run: {login_hint(org)}"
                f"\nIf the error continues, open {org} once in a browser to sign in."
            )
        fail(message)


def api(org, url, params=None):
    with request(org, url, params) as response:
        return json.load(response)


# --------------------------------------------------------------------------- #
# Listing
# --------------------------------------------------------------------------- #


def find_pipeline(org, project, wanted):
    definitions = api(
        org, f"{org}/{project}/_apis/build/definitions", {"api-version": "7.0"}
    )["value"]
    if wanted.isdigit():
        match = [d for d in definitions if d["id"] == int(wanted)]
    else:
        match = [d for d in definitions if d["name"].lower() == wanted.lower()]
    if not match:
        names = ", ".join(f"{d['name']} ({d['id']})" for d in definitions)
        fail(f"unknown pipeline {wanted!r}. Available: {names}")
    return match[0]


def list_runs(org, project, definition_id, top, branch=None):
    params = {
        "api-version": "7.0",
        "definitions": definition_id,
        "$top": top,
        "queryOrder": "finishTimeDescending",
        "statusFilter": "completed",
    }
    if branch:
        params["branchName"] = (
            branch if branch.startswith("refs/") else f"refs/heads/{branch}"
        )
    return api(org, f"{org}/{project}/_apis/build/builds", params)["value"]


def list_artifacts(org, project, run_id):
    return api(
        org,
        f"{org}/{project}/_apis/build/builds/{run_id}/artifacts",
        {"api-version": "7.0"},
    )["value"]


def container_files(org, artifact):
    """Returns the files of a Container artifact, sorted by path.

    `resource.data` looks like `#/76479427/<artifact name>`, which holds the
    container id and the root path inside it.
    """
    match = re.match(r"#/(\d+)/(.*)", artifact["resource"]["data"])
    if not match:
        fail(f"cannot read container id from {artifact['resource']['data']!r}")
    container_id, root = match.group(1), match.group(2)
    items = api(
        org,
        f"{org}/_apis/resources/Containers/{container_id}",
        {"itemPath": root, "isShallow": "false", "api-version": "4.1-preview.4"},
    )["value"]
    files = [item for item in items if item["itemType"] == "file"]
    for item in files:
        item["relpath"] = item["path"][len(root) + 1 :] or item["path"]
    return sorted(files, key=lambda item: item["relpath"])


def run_label(run):
    finished = (run.get("finishTime") or "")[:16].replace("T", " ")
    branch = run.get("sourceBranch", "?")
    pull = re.match(r"refs/pull/(\d+)/merge", branch)
    branch = (
        f"PR {pull.group(1)}" if pull else re.sub(r"^refs/(heads|tags)/", "", branch)
    )
    return f"{run['id']:<8} {run.get('result', '?'):<10} {finished:<17} {branch}"


# --------------------------------------------------------------------------- #
# Downloading
# --------------------------------------------------------------------------- #


def download(org, url, dest, expected_size=0):
    """Streams `url` into `dest`, decompressing the gzip transfer encoding.

    The container API serves stored files with `Content-Encoding: gzip` even
    when identity encoding is asked for, so the body is inflated here.
    """
    os.makedirs(os.path.dirname(os.path.abspath(dest)) or ".", exist_ok=True)
    partial = f"{dest}.part"
    with request(org, url) as response:
        gzipped = response.headers.get("Content-Encoding", "") == "gzip"
        # 16 + MAX_WBITS tells zlib to expect a gzip header.
        decompressor = zlib.decompressobj(16 + zlib.MAX_WBITS) if gzipped else None
        written = 0
        with open(partial, "wb") as handle:
            while True:
                chunk = response.read(CHUNK)
                if not chunk:
                    break
                if decompressor:
                    chunk = decompressor.decompress(chunk)
                handle.write(chunk)
                written += len(chunk)
                progress(dest, written, expected_size)
            if decompressor:
                tail = decompressor.flush()
                handle.write(tail)
                written += len(tail)
    os.replace(partial, dest)
    progress(dest, written, expected_size, end=True)


def progress(dest, written, total, end=False):
    if not sys.stderr.isatty() and not end:
        return
    name = os.path.basename(dest)
    if total:
        line = (
            f"  {name}: {human(written)} / {human(total)} "
            f"({100 * written / total:.0f}%)"
        )
    else:
        line = f"  {name}: {human(written)}"
    sys.stderr.write(f"\r{line:<78}" + ("\n" if end else ""))
    sys.stderr.flush()


# --------------------------------------------------------------------------- #
# Interactive selection
# --------------------------------------------------------------------------- #


def ask(prompt):
    if not sys.stdin.isatty():
        fail(f"{prompt} - no terminal to ask on, pass the value as an option")
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        sys.exit("\nAborted.")


def fzf_pick(labels, prompt, header="", multi=False):
    """Returns the indexes picked in fzf, or None when fzf cannot be used."""
    if not (shutil.which("fzf") and sys.stdin.isatty() and sys.stdout.isatty()):
        return None
    command = [
        "fzf",
        "--no-sort",
        "--reverse",
        "--height=~50%",
        "--delimiter=\t",
        "--with-nth=2..",
        f"--prompt={prompt} ❯ ",
    ]
    if multi:
        command += ["--multi", "--bind=ctrl-a:select-all"]
        hint = "Tab=select  Ctrl-A=select all  Enter=download  Esc=quit"
        header = f"{hint}\n{header}" if header else hint
    if header:
        command.append(f"--header={header}")
    lines = "".join(f"{index}\t{label}\n" for index, label in enumerate(labels))
    proc = subprocess.run(command, input=lines, stdout=subprocess.PIPE, text=True)
    if proc.returncode == 2:
        # fzf could not use the terminal; its error is already on stderr.
        print("fzf failed; using the numbered menu.", file=sys.stderr)
        return None
    if proc.returncode != 0 or not proc.stdout.strip():
        sys.exit("Aborted.")
    return [int(line.split("\t", 1)[0]) for line in proc.stdout.splitlines()]


def pick_one(items, labels, what, header=""):
    picked = fzf_pick(labels, what.removeprefix("a ").removeprefix("an "), header)
    if picked is not None:
        print(f"       {labels[picked[0]]}")
        return items[picked[0]]
    if header:
        print(f"       {header}")
    for index, label in enumerate(labels, 1):
        print(f"  {index:>3}) {label}")
    if not sys.stdin.isatty():
        print(
            f"Taking the first {what.removeprefix('a ').removeprefix('an ')} "
            f"(no terminal to ask on)."
        )
        return items[0]
    while True:
        answer = ask(f"Select {what} [1-{len(items)}, default 1]: ") or "1"
        if answer.isdigit() and 1 <= int(answer) <= len(items):
            return items[int(answer) - 1]
        print("Not a valid choice.")


def free_name(dest, taken):
    """Returns `dest` with the first `-N` suffix that no file uses."""
    stem, ext = os.path.splitext(dest)
    number = 1
    while f"{stem}-{number}{ext}" in taken or os.path.exists(f"{stem}-{number}{ext}"):
        number += 1
    return f"{stem}-{number}{ext}"


def check_dest(dest, taken=()):
    """Asks what to do when `dest` exists: returns the path to write, or None.

    `taken` holds the paths that earlier files of the same run will write.
    """

    def used(path):
        return path in taken or os.path.exists(path)

    if not used(dest):
        return dest
    if not sys.stdin.isatty():
        fail(f"{dest} exists. Remove it or use another --output.")
    while True:
        answer = ask(f"{dest} exists. [o]verwrite, [r]ename or [c]ancel? ").lower()
        if answer in ("o", "overwrite"):
            return dest
        if answer in ("c", "cancel"):
            print(f"  Skipped {dest}")
            return None
        if answer in ("r", "rename"):
            default = free_name(dest, taken)
            name = ask(f"New name [{os.path.basename(default)}]: ")
            if not name:
                return default
            renamed = os.path.join(os.path.dirname(dest), name)
            if not used(renamed):
                return renamed
            print(f"{renamed} exists too.")
            dest = renamed
            continue
        print("Not a valid choice.")


def pick_many(items, labels, what):
    picked = fzf_pick(labels, what, multi=True)
    if picked is not None:
        print("\n".join(f"  {labels[index]}" for index in picked))
        return [items[index] for index in picked]
    for index, label in enumerate(labels, 1):
        print(f"  {index:>3}) {label}")
    while True:
        answer = ask(f"Select {what} (e.g. 1,3-5 or * for all): ")
        if answer == "*":
            return items
        chosen, valid = [], True
        for part in (piece.strip() for piece in answer.split(",") if piece.strip()):
            bounds = part.split("-", 1)
            if not all(bound.isdigit() for bound in bounds):
                valid = False
                break
            first, last = int(bounds[0]), int(bounds[-1])
            if not 1 <= first <= last <= len(items):
                valid = False
                break
            chosen.extend(items[first - 1 : last])
        if valid and chosen:
            return chosen
        print("Not a valid choice.")


# --------------------------------------------------------------------------- #


def main():
    parser = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="\n".join(__doc__.splitlines()[2:]),
    )
    parser.add_argument(
        "-p",
        "--pipeline",
        default=DEFAULT_PIPELINE,
        help=f"pipeline name or id (default: {DEFAULT_PIPELINE})",
    )
    parser.add_argument(
        "-r", "--run-id", type=int, help="run to use instead of choosing one"
    )
    parser.add_argument(
        "--latest", action="store_true", help="take the newest run without asking"
    )
    parser.add_argument("-b", "--branch", help="only show runs of this branch or tag")
    parser.add_argument(
        "-a", "--artifact", help="artifact name instead of choosing one"
    )
    parser.add_argument(
        "-f",
        "--file",
        action="append",
        default=[],
        metavar="PATH",
        help="file inside the artifact (repeatable, '*' for every file)",
    )
    parser.add_argument(
        "-o",
        "--output",
        default=".",
        metavar="DIR",
        help="directory to write into (default: .)",
    )
    parser.add_argument(
        "-n",
        "--top",
        type=int,
        default=15,
        metavar="N",
        help="number of runs to list (default: 15)",
    )
    parser.add_argument(
        "-l", "--list", action="store_true", help="only list, download nothing"
    )
    parser.add_argument(
        "--zip", action="store_true", help="download the whole artifact as a zip"
    )
    args = parser.parse_args()

    org, project = az_defaults()

    # Step 1: the run.
    if args.run_id:
        run_id = args.run_id
    else:
        pipeline = find_pipeline(org, project, args.pipeline)
        runs = list_runs(org, project, pipeline["id"], args.top, args.branch)
        if not runs:
            fail(f"no completed run for pipeline {pipeline['name']}")
        print(
            f"Runs of {pipeline['name']} "
            f"({'branch ' + args.branch if args.branch else 'all branches'}):"
        )
        header = f"{'run':<8} {'result':<10} {'finished':<17} branch"
        labels = [run_label(run) for run in runs]
        if args.list and not (args.artifact or args.file or args.latest):
            print(f"       {header}")
            print("\n".join(f"       {label}" for label in labels))
            return
        if args.latest:
            print(f"       {header}\n       {labels[0]}")
            run_id = runs[0]["id"]
        else:
            run_id = pick_one(runs, labels, "a run", header)["id"]

    # Step 2: the artifact.
    artifacts = list_artifacts(org, project, run_id)
    if not artifacts:
        fail(f"run {run_id} published no artifact")
    labels = [
        f"{artifact['name']}  "
        f"[{human(artifact['resource'].get('properties', {}).get('artifactsize', 0))}]"
        for artifact in artifacts
    ]
    if args.artifact:
        match = [a for a in artifacts if a["name"] == args.artifact]
        if not match:
            fail(
                f"run {run_id} has no artifact {args.artifact!r}. Available: "
                + ", ".join(a["name"] for a in artifacts)
            )
        artifact = match[0]
    else:
        print(f"\nArtifacts of run {run_id}:")
        if args.list and not args.file:
            print("\n".join(f"  {label}" for label in labels))
            return
        artifact = pick_one(artifacts, labels, "an artifact")

    # Step 3: the files, or the complete zip.
    if args.zip or artifact["resource"]["type"] != "Container":
        if not args.zip:
            print(
                f"\n{artifact['name']} is a "
                f"{artifact['resource']['type']} artifact; only the complete "
                f"zip can be fetched."
            )
        dest = os.path.join(args.output, f"{artifact['name']}.zip")
        if args.list:
            print(f"  {dest} <- {artifact['resource']['downloadUrl']}")
            return
        dest = check_dest(dest)
        if not dest:
            return
        print(f"\nDownloading {artifact['name']} as {dest}", flush=True)
        download(org, artifact["resource"]["downloadUrl"], dest)
        return

    files = container_files(org, artifact)
    if not files:
        fail(f"artifact {artifact['name']} holds no file")
    labels = [
        f"{item['relpath']:<62} {human(item['fileLength']):>10}" for item in files
    ]
    if args.file:
        if "*" in args.file:
            chosen = files
        else:
            by_path = {item["relpath"]: item for item in files}
            chosen = []
            for wanted in args.file:
                if wanted not in by_path:
                    fail(
                        f"no file {wanted!r} in {artifact['name']}. "
                        "Use --list to see the available files."
                    )
                chosen.append(by_path[wanted])
    else:
        print(f"\nFiles in {artifact['name']}:")
        if args.list:
            print("\n".join(f"  {label}" for label in labels))
            return
        chosen = pick_many(files, labels, "files")

    # Ask about existing files before the first download, not in the middle.
    jobs = []
    for item in chosen:
        dest = os.path.join(args.output, os.path.basename(item["relpath"]))
        dest = check_dest(dest, {path for _, path in jobs})
        if dest:
            jobs.append((item, dest))
    if not jobs:
        return
    total = sum(item["fileLength"] for item, _ in jobs)
    print(
        f"\nDownloading {len(jobs)} file(s), {human(total)} into "
        f"{os.path.abspath(args.output)}",
        flush=True,
    )
    for item, dest in jobs:
        download(org, item["contentLocation"], dest, item["fileLength"])


if __name__ == "__main__":
    main()

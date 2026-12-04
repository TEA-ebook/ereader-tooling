# github_headers_first

Userscript for github.com. It shows each C/C++ header directly before the source file with the same base name (for example `reader.h` before `reader.cpp`). It changes the order of the diffs and of the file tree.

The script works on these pages:

- The files of a pull request (`/pull/123/files` or `/pull/123/changes`).
- One commit of a pull request (`/pull/123/commits/<sha>`).
- A single commit (`/commit/<sha>`).

The script changes only the display order. It does not change the pull request or the commit.

The pairing logic comes from the [bookmarklet gist](https://gist.github.com/71/80a51cffe04425a7efe11656dbc53459) by GitHub user 71.

## Install

1. Install a userscript manager in your browser:
   - [Tampermonkey](https://www.tampermonkey.net/) (Chrome, Firefox, Edge)
   - [Violentmonkey](https://violentmonkey.github.io/) (Firefox)
2. Open the raw URL: **[install github_headers_first.user.js](https://raw.githubusercontent.com/TEA-ebook/ereader-tooling/main/github_headers_first/github_headers_first.user.js)**. The manager shows an install page.
3. Click **Install**.

On Chrome and Edge, Tampermonkey needs **Allow User Scripts**. See the steps in the [qt_doc_version_switcher README](../qt_doc_version_switcher/README.md#tampermonkey-on-chrome--edge).

## Troubleshoot

The script writes its counts to the browser console, with the `[headers-first]` prefix, at the **Verbose** (debug) level. If a header does not move, open the console and read these lines.

The script moves a header only when GitHub shows the header and its source in the same list. GitHub loads the diffs while you scroll, so a pair can move when its second diff loads.

## Updates

The script updates automatically from the `main` branch. To get an update now, use the update check of your userscript manager.

For maintainers: increase `@version` in the script header each time you push a change. Without that, users do not get the update.

// ==UserScript==
// @name        GitHub diff: headers before sources
// @namespace   local.userscripts
// @version     1.5.0
// @description In a GitHub pull request review or a single commit view, shows each C/C++ header directly before the source file with the same base name, in the diffs and in the file tree.
// @author      Maxime Mikotajewski, Adrien ALBOUY
// @match       https://github.com/*
// @updateURL   https://raw.githubusercontent.com/TEA-ebook/ereader-tooling/main/github_headers_first/github_headers_first.user.js
// @downloadURL https://raw.githubusercontent.com/TEA-ebook/ereader-tooling/main/github_headers_first/github_headers_first.user.js
// @grant       none
// @run-at      document-idle
// ==/UserScript==

// The pairing logic comes from the bookmarklet gist by GitHub user 71:
// https://gist.github.com/71/80a51cffe04425a7efe11656dbc53459
//
// The React review page re-creates an element that a script moves in the DOM, and the moved copy stays
// in a loading state forever. So the script does not move elements that share a parent: it sets the CSS
// `order` property of each element in a flex column, and the DOM order stays the order that React expects.

(() => {
  "use strict";

  const LOG_PREFIX = "[headers-first]";

  // Each entry is [extensions of the file to show first, extensions of the file to show after it].
  const SHOW_BEFORE = [
    [/\.(h|hh|hpp|h\+\+)$/, /\.(c|cc|cpp|c\+\+)$/],
  ];

  // GitHub loads pages without a full reload, so the script runs on all of github.com and checks the path itself.
  // The script works on these pages:
  // - the files of a pull request: /owner/repo/pull/123/files or /owner/repo/pull/123/changes
  // - one commit of a pull request: /owner/repo/pull/123/commits/<sha>
  // - a single commit: /owner/repo/commit/<sha>
  const DIFF_PAGE_PATHS = [
    /^\/[^/]+\/[^/]+\/pull\/\d+\/(files|changes|commits\/[0-9a-f]+)/,
    /^\/[^/]+\/[^/]+\/commit\/[0-9a-f]+/,
  ];

  const all = (selector) => Array.from(document.querySelectorAll(selector));

  // GitHub serves two review pages: the React page (the gist selectors, as of 2025-08-20)
  // and the classic server-rendered page (selectors read from github.com on 2026-11-03).
  // The React commit page (read from github.com on 2026-12-04) has the same file tree items
  // as the React pull request page, in the `#diff_file_tree` element instead of `#pr-file-tree`.
  // Each file tree layout lists its file items in page order and reads the file path of one item.
  const FILE_TREE_LAYOUTS = [
    {
      name: "React file tree",
      items: () => all(":is(#pr-file-tree, #diff_file_tree) li:not([aria-expanded])"),
      path: (item) => item?.id ?? "",
    },
    {
      name: "classic file tree",
      items: () => all("file-tree li[data-tree-entry-type='file']"),
      path: (item) => item?.querySelector("[data-filterable-item-text]")?.textContent.trim() ?? "",
    },
  ];

  // Returns the path without the extension that the pattern matches, or null when the pattern does not match.
  function stripExtension(path, pattern) {
    const base = path.replace(pattern, "");
    if (base === path) {
      return null;
    }
    return base;
  }

  // Returns true when the file at `path` must be shown before the file at `otherPath`.
  function mustShowBefore(path, otherPath) {
    return SHOW_BEFORE.some(([firstPattern, secondPattern]) => {
      const firstBase = stripExtension(path, firstPattern);
      const secondBase = stripExtension(otherPath, secondPattern);
      return firstBase !== null && firstBase === secondBase;
    });
  }

  // Returns the children of `parent` in display order: each header directly before its source.
  function displaySequence(parent, headerBySource) {
    const headers = new Set(headerBySource.values());
    return Array.from(parent.children)
      .filter((child) => !headers.has(child))
      .flatMap((child) => (headerBySource.has(child) ? [headerBySource.get(child), child] : [child]));
  }

  // Shows the children of `parent` in the order of `sequence` with CSS, and returns how many children changed order.
  function applyDisplayOrder(parent, sequence) {
    const display = getComputedStyle(parent).display;
    const isFlexOrGrid = /flex|grid/.test(display);
    if (!isFlexOrGrid) {
      parent.style.display = "flex";
      parent.style.flexDirection = "column";
    }
    const changes = sequence
      .map((child, index) => ({ child, order: String(index) }))
      .filter(({ child, order }) => child.style.order !== order);
    changes.forEach(({ child, order }) => {
      child.style.order = order;
    });
    return changes.length;
  }

  function describe(element) {
    const firstClass = String(element.className).split(" ")[0];
    return `${element.tagName.toLowerCase()}#${element.id.slice(0, 16)}.${firstClass}`;
  }

  // Shows each header element before its source element with a CSS order, and returns a report.
  // A CSS order works only between siblings, so the script skips a pair whose elements have different parents
  // and logs the two parents of the skipped pair.
  function showHeadersFirst(pairs) {
    const siblingPairs = pairs.filter(({ header, source }) => header.parentElement === source.parentElement);
    const splitPairs = pairs.filter(({ header, source }) => header.parentElement !== source.parentElement);
    splitPairs.forEach(({ header, source }) =>
      console.debug(LOG_PREFIX, "skipped pair with different parents:", describe(header.parentElement), "and", describe(source.parentElement)),
    );

    const parents = [...new Set(siblingPairs.map(({ source }) => source.parentElement))];
    const reordered = parents.map((parent) => {
      const headerBySource = new Map(
        siblingPairs
          .filter(({ source }) => source.parentElement === parent)
          .map(({ header, source }) => [source, header]),
      );
      return applyDisplayOrder(parent, displaySequence(parent, headerBySource));
    });
    const changed = reordered.reduce((sum, count) => sum + count, 0);
    return `${siblingPairs.length} sibling pairs, ${splitPairs.length} skipped, ${changed} changed`;
  }

  // Returns each header item that comes directly after its source item in the DOM order of the file tree.
  function fileTreePairs(layout) {
    const items = layout.items();
    const pairs = items
      .map((item, index) => ({ header: item, source: items[index - 1] }))
      .filter(({ header, source }) => mustShowBefore(layout.path(header), layout.path(source)));
    return { items, pairs };
  }

  function reorderFileTree(layout) {
    const { items, pairs } = fileTreePairs(layout);
    return `${layout.name}: ${items.length} found, ${showHeadersFirst(pairs)}`;
  }

  // Returns the paths of all files in the diff that the file trees or the classic diffs list.
  function knownPaths() {
    const treePaths = FILE_TREE_LAYOUTS.flatMap((layout) => layout.items().map(layout.path));
    const classicDiffPaths = all("copilot-diff-entry[data-file-path]").map((entry) => entry.dataset.filePath);
    return [...new Set([...treePaths, ...classicDiffPaths])].filter((path) => path !== "");
  }

  const diffIdByPath = new Map();

  // GitHub sets the id of each diff panel to "diff-" followed by the SHA-256 hex digest of the file path,
  // on the React pages and on the classic page. The id does not depend on the CSS classes of the panel.
  async function diffId(path) {
    if (!diffIdByPath.has(path)) {
      const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(path));
      const hex = Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("");
      diffIdByPath.set(path, `diff-${hex}`);
    }
    return diffIdByPath.get(path);
  }

  const DIFF_PANEL_ID = /^diff-[0-9a-f]{64}$/;

  function diffPanels() {
    return all("[id^='diff-']").filter((element) => DIFF_PANEL_ID.test(element.id));
  }

  // Returns true when `element` exists and contains exactly one diff panel.
  function holdsOneDiff(element, panels) {
    if (element === null) {
      return false;
    }
    return panels.filter((panel) => element.contains(panel)).length === 1;
  }

  // Returns the largest wrapper of `panel` that contains no other diff panel.
  // On the React page (2026-11-03), this wrapper is the `diffEntry` element in the flex column of diffs.
  function diffWrapper(panel, panels) {
    let wrapper = panel;
    while (holdsOneDiff(wrapper.parentElement, panels)) {
      wrapper = wrapper.parentElement;
    }
    return wrapper;
  }

  // Returns true when both panels are in the page and the source panel comes before the header panel in the DOM.
  function sourceComesFirst(headerPanel, sourcePanel) {
    const bothRendered = headerPanel !== null && sourcePanel !== null;
    if (!bothRendered) {
      return false;
    }
    return (sourcePanel.compareDocumentPosition(headerPanel) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0;
  }

  async function reorderDiffs() {
    const paths = knownPaths();
    const pathPairs = paths.flatMap((header) =>
      paths.filter((source) => mustShowBefore(header, source)).map((source) => ({ header, source })),
    );
    const panelPairs = await Promise.all(
      pathPairs.map(async ({ header, source }) => ({
        header: document.getElementById(await diffId(header)),
        source: document.getElementById(await diffId(source)),
      })),
    );
    const panels = diffPanels();
    const wrapperPairs = panelPairs
      .filter(({ header, source }) => sourceComesFirst(header, source))
      .map(({ header, source }) => ({ header: diffWrapper(header, panels), source: diffWrapper(source, panels) }));
    return `diffs: ${paths.length} paths, ${showHeadersFirst(wrapperPairs)}`;
  }

  let lastReport = "";

  async function reorderPage() {
    if (!DIFF_PAGE_PATHS.some((pattern) => pattern.test(location.pathname))) {
      return;
    }
    const treeReports = FILE_TREE_LAYOUTS.map(reorderFileTree);
    const diffReport = await reorderDiffs();
    // The script logs the counts only when they change, so that the console shows what the script found.
    const report = [...treeReports, diffReport].join("; ");
    if (report !== lastReport) {
      lastReport = report;
      console.debug(LOG_PREFIX, report);
    }
  }

  // GitHub adds diffs while the user scrolls, and replaces the page content on navigation.
  // The observer watches only added and removed elements, so the CSS order that the script sets does not trigger it.
  new MutationObserver(reorderPage).observe(document.body, { childList: true, subtree: true });
  reorderPage();
})();

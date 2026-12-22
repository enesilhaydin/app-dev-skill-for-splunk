#!/usr/bin/env python3
"""Print the current Splunk AppInspect check catalogue as compact Markdown.

    python3 appinspect_catalog.py                    # every check, grouped
    python3 appinspect_catalog.py --grep python      # only checks mentioning "python"
    python3 appinspect_catalog.py --group "Saved search"
    python3 appinspect_catalog.py --names-only
    python3 appinspect_catalog.py --from-file saved_page.html
    python3 appinspect_catalog.py --out /tmp/appinspect-checks.md
    python3 appinspect_catalog.py --diff             # what changed since the skill was last revised

`--diff` compares the live list with `references/appinspect-checks.snapshot.txt`
(or the file you name) and prints the checks that appeared and the ones that
are gone. Exit code 1 when anything differs. See `references/maintenance.md`.

AppInspect adds and tightens checks several times a year, so a list frozen
into documentation goes stale. This reads the live "Splunk AppInspect check
criteria" page and reduces it to one line per check:

    - `check_name` [cloud]: what the check enforces

`[cloud]` means the check is part of Splunk Cloud vetting / Splunkbase review.
The installed CLI is the other source of truth and works offline:

    splunk-appinspect list checks --included-tags cloud
    splunk-appinspect list checks --included-tags future     # upcoming failures

Standard library only. One run reads one public documentation page, as a
browser would; nothing is uploaded and nothing is stored unless --out is
given. For automated or frequent use (CI), use the installed CLI instead of
this script.
"""
from __future__ import annotations

import argparse
import html
import re
import sys
import urllib.request
from pathlib import Path

URL = "https://dev.splunk.com/enterprise/reference/appinspect/appinspectcheck/"
UA = "Mozilla/5.0 (compatible; appinspect-catalog/1.0)"
SNAPSHOT = Path(__file__).resolve().parent.parent / "references" / "appinspect-checks.snapshot.txt"


def text(fragment: str) -> str:
    fragment = re.sub(r"<code[^>]*>(.*?)</code>", r"`\1`", fragment, flags=re.S)
    fragment = re.sub(r"<[^>]+>", "", fragment)
    cleaned = re.sub(r"\s+", " ", html.unescape(fragment)).strip()
    return cleaned.replace("⁠", "").replace("(Opens new window)", "").strip()


def parse(page: str) -> list[dict]:
    start = page.find("<h1")
    if start != -1:
        page = page[start:]
    parts = re.split(r"(<h2[^>]*>.*?</h2>)", page, flags=re.S)
    groups: list[dict] = []
    for idx in range(1, len(parts), 2):
        heading = text(parts[idx])
        body = parts[idx + 1] if idx + 1 < len(parts) else ""
        table = re.search(r"<table.*?</table>", body, re.S)
        if not table:
            continue
        rows = re.findall(r"<tr.*?</tr>", table.group(0), re.S)
        if not rows:
            continue
        header = [text(c) for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", rows[0], re.S)]
        tag_cols = header[1:-1]
        checks = []
        for row in rows[1:]:
            cells = [text(c) for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row, re.S)]
            if len(cells) < 2:
                continue
            tags = [t for t, mark in zip(tag_cols, cells[1:-1]) if mark.lower() == "x" and t != "splunk_appinspect"]
            checks.append({"name": cells[0], "tags": tags, "description": cells[-1]})
        groups.append({"group": heading, "intro": text(body[: table.start()]), "checks": checks})
    return groups


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Print the live AppInspect check catalogue.")
    parser.add_argument("--url", default=URL)
    parser.add_argument("--from-file", type=Path, help="parse a saved copy of the page instead of fetching")
    parser.add_argument("--grep", help="keep checks whose name or description contains this text (case-insensitive)")
    parser.add_argument("--group", help="keep groups whose title contains this text (case-insensitive)")
    parser.add_argument("--tag", help="keep checks carrying this tag, e.g. cloud")
    parser.add_argument("--names-only", action="store_true")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--diff", type=Path, nargs="?", const=SNAPSHOT, metavar="NAMES_FILE",
                        help="compare with a saved --names-only list (default: the snapshot shipped in references/)")
    args = parser.parse_args(argv[1:])

    if args.from_file:
        page = args.from_file.read_text(encoding="utf-8", errors="replace")
    else:
        request = urllib.request.Request(args.url, headers={"User-Agent": UA, "Accept": "text/html"})
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                page = response.read().decode("utf-8", errors="replace")
        except Exception as exc:  # noqa: BLE001 - any transport failure gets the same advice
            print(f"could not fetch {args.url}: {exc}", file=sys.stderr)
            if "CERTIFICATE_VERIFY_FAILED" in str(exc):
                print("this Python has no CA certificates (common with python.org builds on macOS: run its "
                      "'Install Certificates.command'), or try another interpreter; do not switch verification off",
                      file=sys.stderr)
            print("fallback: `splunk-appinspect list checks` or open the page in a browser and use --from-file",
                  file=sys.stderr)
            return 1

    groups = parse(page)
    if not groups:
        print("no check tables found: the page layout may have changed", file=sys.stderr)
        return 1

    if args.diff:
        try:
            known = {line.strip() for line in args.diff.read_text(encoding="utf-8").splitlines() if line.strip()}
        except OSError as exc:
            print(f"could not read {args.diff}: {exc}", file=sys.stderr)
            return 2
        live = {check["name"]: check for group in groups for check in group["checks"]}
        added = [check for name, check in live.items() if name not in known]
        gone = sorted(known - set(live))
        print(f"{len(live)} checks now, {len(known)} in {args.diff.name}: {len(added)} new, {len(gone)} gone")
        for check in added:
            tags = f" [{', '.join(check['tags'])}]" if check["tags"] else ""
            print(f"+ `{check['name']}`{tags}: {check['description']}")
        for name in gone:
            print(f"- `{name}`")
        return 1 if added or gone else 0

    needle = args.grep.lower() if args.grep else None
    lines: list[str] = []
    total = shown = 0
    for group in groups:
        total += len(group["checks"])
        if args.group and args.group.lower() not in group["group"].lower():
            continue
        selected = []
        for check in group["checks"]:
            if args.tag and args.tag not in check["tags"]:
                continue
            if needle and needle not in check["name"].lower() and needle not in check["description"].lower():
                continue
            selected.append(check)
        if not selected:
            continue
        shown += len(selected)
        if args.names_only:
            lines.extend(check["name"] for check in selected)
            continue
        lines.append(f"\n## {group['group']}\n")
        if group["intro"] and not needle:
            lines.append(group["intro"] + "\n")
        for check in selected:
            tags = f" [{', '.join(check['tags'])}]" if check["tags"] else ""
            lines.append(f"- `{check['name']}`{tags}: {check['description']}")
    header = [] if args.names_only else [f"# AppInspect checks ({shown} shown of {total}) - source: {args.url}"]
    output = "\n".join(header + lines) + "\n"
    if args.out:
        args.out.write_text(output, encoding="utf-8")
        print(f"{shown} of {total} checks -> {args.out}")
    else:
        sys.stdout.write(output)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

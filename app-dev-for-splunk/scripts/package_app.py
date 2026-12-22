#!/usr/bin/env python3
"""Build a clean, reproducible Splunk app package (.tgz / .tar.gz / .spl).

    python3 package_app.py <app_dir> [-o dist] [--ext tgz|tar.gz|spl]
                           [--exclude GLOB ...] [--keep-tests] [--dry-run]

Why a script instead of a tar one-liner: most packaging failures in AppInspect
and Splunkbase review come from what the developer's machine leaks into the
archive (local/, dotfiles, macOS AppleDouble files, __pycache__, lock files,
world-writable modes, a root folder that does not match the app id). This
builds the archive member by member so none of that depends on the host OS or
on which tar is installed.

What it guarantees
  * exactly one top-level directory, named after [package] id in app.conf
  * no local/, metadata/local.meta, dotfiles, __MACOSX, __pycache__, *.pyc/pyo,
    editor/OS junk, lock files, nested archives are reported (not silently kept)
  * modes normalised: directories 755, files 644, and 755 only for files under
    a bin/ directory that were already executable
  * owner/group scrubbed (uid/gid 0, empty names) so the developer's account
    name is not shipped
  * symlinks resolved to regular files; a symlink that leaves the app is an error
  * the result is re-opened and verified before the script reports success

Exit codes: 0 ok, 1 packaging problem, 2 usage error.
Standard library only; runs on Python 3.8+ on Linux, macOS and Windows.
"""
from __future__ import annotations

import argparse
import fnmatch
import gzip
import hashlib
import io
import os
import re
import stat
import sys
import tarfile
import time
from pathlib import Path

# Never shipped. Patterns are matched against each path component and against
# the app-relative POSIX path.
ALWAYS_EXCLUDE_NAMES = {
    "local",                # instance-specific overrides (only at the app root)
    "__pycache__",
    "__MACOSX",
    "node_modules",
    "Thumbs.db",
    "thumbs.db",
    "desktop.ini",
}
# Dot-entries that are always debris, wherever they sit.
DOT_DEBRIS_GLOBS = [
    "._*", ".DS_Store", ".git", ".gitignore", ".gitattributes", ".gitkeep", ".github", ".gitlab-ci.yml",
    ".svn", ".hg", ".venv", ".env", ".env.*", ".idea", ".vscode", ".claude", ".cursor",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox", ".coverage", ".lock", ".slimignore",
    ".uccignore", ".python-version", ".editorconfig", ".pre-commit-config.yaml", ".dockerignore",
]
ALWAYS_EXCLUDE_GLOBS = [
    "*.pyc",
    "*.pyo",
    "*.swp",
    "*.swo",
    "*~",
    "*.orig",
    "*.rej",
    "*.bak",
    "*.lock",               # uv / pip leave bin/lib/.lock or *.lock behind
    "*.log",
]
ROOT_ONLY_EXCLUDE = {"local", "dist", "build", "tests", "test", "venv", "env"}
NESTED_ARCHIVE_GLOBS = ["*.tgz", "*.tar.gz", "*.tar", "*.spl", "*.zip", "*.7z", "*.rar"]
ID_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.\-]*$")
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.\-]+)?$")


def read_conf(path: Path) -> dict[str, dict[str, str]]:
    """Minimal Splunk .conf reader (enough for app.conf)."""
    stanzas: dict[str, dict[str, str]] = {}
    current = stanzas.setdefault("default", {})
    pending = ""
    for raw in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        line = pending + raw
        pending = ""
        if line.endswith("\\"):
            pending = line[:-1] + "\n"
            continue
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("[") and stripped.endswith("]"):
            current = stanzas.setdefault(stripped[1:-1], {})
            continue
        if "=" in stripped:
            key, _, value = stripped.partition("=")
            current[key.strip()] = value.strip()
    return stanzas


def fail(message: str) -> "NoReturn":  # type: ignore[name-defined]
    print(f"ERROR: {message}", file=sys.stderr)
    sys.exit(1)


def is_excluded(rel: str, parts: tuple[str, ...], extra: list[str], keep_tests: bool) -> str | None:
    """Return the reason a path is excluded, or None to keep it."""
    if parts and parts[0] in ROOT_ONLY_EXCLUDE:
        if not (keep_tests and parts[0] in {"tests", "test"}):
            return f"root-level '{parts[0]}/' is not part of a shipped app"
    if rel == "metadata/local.meta":
        return "metadata/local.meta is instance state"
    # Vendored wheels legitimately carry dot-directories (numpy/.libs, .dylibs), and
    # AppInspect tolerates hidden entries under bin/ and lib/. Everywhere else a
    # dot-entry fails packaging standards, so it is dropped.
    in_code_tree = bool(parts) and (parts[0] in {"bin", "lib"} or (len(parts) > 1 and parts[1] == "bin"))
    for part in parts:
        if part in ALWAYS_EXCLUDE_NAMES and part != "local":
            return f"'{part}' is build/OS debris"
        for glob in DOT_DEBRIS_GLOBS + ALWAYS_EXCLUDE_GLOBS:
            if fnmatch.fnmatchcase(part, glob):
                return f"matches '{glob}'"
        if part.startswith(".") and not in_code_tree:
            return "hidden files are not allowed in an app package"
    for glob in extra:
        if fnmatch.fnmatchcase(rel, glob) or any(fnmatch.fnmatchcase(p, glob) for p in parts):
            return f"matches --exclude '{glob}'"
    return None


def under_bin(parts: tuple[str, ...]) -> bool:
    """bin/ at the app root or an architecture directory such as linux_x86_64/bin/."""
    return "bin" in parts[:-1] and (parts[0] == "bin" or (len(parts) > 2 and parts[1] == "bin"))


def collect(app_dir: Path, extra: list[str], keep_tests: bool):
    kept: list[tuple[Path, str]] = []
    dropped: list[tuple[str, str]] = []
    problems: list[str] = []
    root_real = app_dir.resolve()
    for dirpath, dirnames, filenames in os.walk(app_dir, followlinks=False):
        here = Path(dirpath)
        rel_dir = here.relative_to(app_dir)
        # prune excluded directories so their contents are not walked
        for name in sorted(dirnames):
            rel = (rel_dir / name).as_posix()
            parts = Path(rel).parts
            reason = is_excluded(rel, parts, extra, keep_tests)
            full = here / name
            if reason:
                dropped.append((rel + "/", reason))
                dirnames.remove(name)
            elif full.is_symlink():
                target = full.resolve()
                if root_real not in target.parents and target != root_real:
                    problems.append(f"symlinked directory leaves the app: {rel} -> {target}")
                else:
                    problems.append(f"symlinked directory inside the app is not supported, copy it instead: {rel}")
                dirnames.remove(name)
        for name in sorted(filenames):
            rel = (rel_dir / name).as_posix()
            parts = Path(rel).parts
            reason = is_excluded(rel, parts, extra, keep_tests)
            full = here / name
            if reason:
                dropped.append((rel, reason))
                continue
            if full.is_symlink():
                target = full.resolve()
                if root_real not in target.parents:
                    problems.append(f"symlink points outside the app: {rel} -> {target}")
                    continue
                if not target.exists():
                    problems.append(f"dangling symlink: {rel}")
                    continue
            if any(fnmatch.fnmatchcase(name, g) for g in NESTED_ARCHIVE_GLOBS):
                problems.append(f"nested archive (not allowed for Splunk Cloud self-service install): {rel}")
                continue
            if " " in name and (name.endswith(".conf") or "/data/ui/" in "/" + rel):
                problems.append(f"file name contains a space: {rel}")
            kept.append((full, rel))
    kept.sort(key=lambda item: item[1])
    return kept, dropped, problems


def build(app_dir: Path, app_id: str, out_path: Path, kept, mtime: int) -> None:
    arch_executables: set[str] = set()

    def add_all(tar_format: int) -> bytes:
        buffer = io.BytesIO()
        # mtime=0 in the gzip header keeps the archive byte-for-byte reproducible
        with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0) as gz:
            with tarfile.open(fileobj=gz, mode="w", format=tar_format) as tar:
                seen_dirs: set[str] = set()

                def add_dir(rel_dir: str) -> None:
                    if rel_dir in seen_dirs:
                        return
                    parent = os.path.dirname(rel_dir)
                    if parent:
                        add_dir(parent)
                    info = tarfile.TarInfo(name=f"{app_id}/{rel_dir}" if rel_dir else app_id)
                    info.type = tarfile.DIRTYPE
                    info.mode = 0o755
                    info.mtime = mtime
                    info.uid = info.gid = 0
                    info.uname = info.gname = ""
                    tar.addfile(info)
                    seen_dirs.add(rel_dir)

                add_dir("")
                for full, rel in kept:
                    parent = os.path.dirname(rel)
                    if parent:
                        add_dir(parent)
                    data = full.read_bytes()          # follows in-app symlinks on purpose
                    src_mode = full.stat().st_mode
                    parts = Path(rel).parts
                    executable = bool(src_mode & stat.S_IXUSR) and under_bin(parts)
                    if executable and parts[0] != "bin":
                        arch_executables.add(rel)
                    info = tarfile.TarInfo(name=f"{app_id}/{rel}")
                    info.size = len(data)
                    info.mode = 0o755 if executable else 0o644
                    info.mtime = mtime
                    info.uid = info.gid = 0
                    info.uname = info.gname = ""
                    tar.addfile(info, io.BytesIO(data))
        return buffer.getvalue()

    try:
        payload = add_all(tarfile.USTAR_FORMAT)       # what Splunk's own packaging docs use
    except ValueError as exc:                          # a path longer than ustar allows
        print(f"note: falling back to GNU tar format ({exc})", file=sys.stderr)
        payload = add_all(tarfile.GNU_FORMAT)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(payload)
    os.chmod(out_path, 0o644)
    if arch_executables:
        print(f"note: {len(arch_executables)} executable file(s) kept under an architecture bin/ directory "
              f"(e.g. {sorted(arch_executables)[0]}); AppInspect's check_for_bin_files expects execute "
              "permission under the app's root bin/ only, so expect a finding to explain or move them",
              file=sys.stderr)


def verify(out_path: Path, app_id: str) -> list[str]:
    issues: list[str] = []
    with tarfile.open(out_path, mode="r:gz") as tar:
        members = tar.getmembers()
    tops = {m.name.split("/", 1)[0] for m in members}
    if tops != {app_id}:
        issues.append(f"archive root must be exactly '{app_id}/', found {sorted(tops)}")
    names = {m.name for m in members}
    if f"{app_id}/default/app.conf" not in names:
        issues.append("default/app.conf is missing from the archive")
    for member in members:
        rel = member.name.split("/", 1)[1] if "/" in member.name else ""
        parts = Path(rel).parts if rel else ()
        in_code_tree = bool(parts) and (parts[0] in {"bin", "lib"} or (len(parts) > 1 and parts[1] == "bin"))
        if any(p.startswith(".") for p in parts) and not in_code_tree:
            issues.append(f"hidden entry in archive: {member.name}")
        if parts[:1] == ("local",) or rel == "metadata/local.meta":
            issues.append(f"instance-local file in archive: {member.name}")
        if member.issym() or member.islnk():
            issues.append(f"link in archive: {member.name}")
        if member.name.startswith("/") or ".." in Path(member.name).parts:
            issues.append(f"unsafe path in archive: {member.name}")
        if member.isfile() and member.mode & 0o022:
            issues.append(f"group/world-writable file: {member.name}")
    return issues


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Build a clean Splunk app package.")
    parser.add_argument("app_dir", type=Path)
    parser.add_argument("-o", "--out-dir", type=Path, default=Path("dist"))
    parser.add_argument("--ext", choices=["tgz", "tar.gz", "spl"], default="tgz")
    parser.add_argument("--exclude", action="append", default=[], metavar="GLOB",
                        help="extra glob to leave out (repeatable)")
    parser.add_argument("--keep-tests", action="store_true", help="ship a root-level tests/ directory")
    parser.add_argument("--dry-run", action="store_true", help="show what would be packaged, write nothing")
    args = parser.parse_args(argv[1:])

    app_dir: Path = args.app_dir
    app_conf = app_dir / "default" / "app.conf"
    if not app_conf.is_file():
        fail(f"{app_conf} not found: this does not look like a Splunk app directory")
    conf = read_conf(app_conf)
    app_id = conf.get("package", {}).get("id") or conf.get("id", {}).get("name") or ""
    if not app_id:
        fail("default/app.conf has no [package] id (it must equal the app folder name)")
    if not ID_RE.match(app_id) or app_id.endswith("."):
        fail(f"[package] id '{app_id}' is not a valid app id (letters, digits, . _ -; no leading digit; no trailing dot)")
    version = conf.get("launcher", {}).get("version") or conf.get("id", {}).get("version") or ""
    if not version:
        fail("default/app.conf has no [launcher] version")
    if not VERSION_RE.match(version):
        print(f"warning: version '{version}' is not Major.Minor.Revision; AppInspect and Splunkbase expect semantic versioning",
              file=sys.stderr)
    id_name = conf.get("id", {}).get("name")
    if id_name and id_name != app_id:
        fail(f"[id] name '{id_name}' differs from [package] id '{app_id}'")
    if app_dir.resolve().name != app_id:
        print(f"note: source folder is '{app_dir.resolve().name}', archive root will be '{app_id}/'", file=sys.stderr)

    kept, dropped, problems = collect(app_dir, args.exclude, args.keep_tests)
    for rel, reason in dropped:
        print(f"  skip  {rel}  ({reason})")
    if problems:
        for problem in problems:
            print(f"ERROR: {problem}", file=sys.stderr)
        return 1
    if not kept:
        fail("nothing left to package")

    out_path = args.out_dir / f"{app_id}-{version}.{args.ext}"
    print(f"{len(kept)} files -> {out_path}")
    if args.dry_run:
        for _, rel in kept:
            print(f"  keep  {rel}")
        return 0

    epoch = os.environ.get("SOURCE_DATE_EPOCH")
    mtime = int(epoch) if epoch and epoch.isdigit() else int(time.time())
    build(app_dir, app_id, out_path, kept, mtime)
    issues = verify(out_path, app_id)
    if issues:
        for issue in issues:
            print(f"ERROR: {issue}", file=sys.stderr)
        out_path.unlink(missing_ok=True)
        return 1
    digest = hashlib.sha256(out_path.read_bytes()).hexdigest()
    print(f"ok  {out_path}  {out_path.stat().st_size} bytes  sha256={digest}")
    print("next: splunk-appinspect inspect <package> --mode precert --included-tags cloud")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

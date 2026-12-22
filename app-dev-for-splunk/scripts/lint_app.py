#!/usr/bin/env python3
"""Static preflight for a Splunk app or add-on: structure, conf syntax, and security smells.

    python3 lint_app.py <app_dir | package.tgz> [--target cloud|enterprise]
                        [--only pkg,app,meta,conf,ext,ui,sec] [--json] [--strict]

Run it before AppInspect, not instead of it. It exists for two reasons:

  1. Speed: it needs no install and finishes in a second, so it can run after
     every edit, while AppInspect runs before packaging.
  2. Coverage AppInspect does not have: things Splunk accepts silently and then
     ignores at runtime (a search command with "_" in its name, `export = SYSTEM`,
     an inputs stanza without `://`), plus security review hints (hard-coded
     secrets, disabled TLS verification, shell injection sinks, unfiltered
     dashboard tokens, endpoints without authentication or capability checks).

Severity
  error  will fail AppInspect / Cloud vetting, or silently not work at runtime
  warn   documented best practice is not followed, or a likely defect
  info   needs a human look (security review item, inventory)

`--target enterprise` downgrades Splunk Cloud-only rules to info. A .tgz/.spl
input is unpacked to a temporary directory and checked as a finished package
(shipping local/ or dotfiles is then an error rather than a reminder).

Exit code: 0 no errors, 1 errors found (or warnings with --strict), 2 usage.
Standard library only, Python 3.8+. Nothing is executed or imported from the app.
"""
from __future__ import annotations

import argparse
import ast
import io
import json
import os
import re
import stat
import struct
import sys
import tarfile
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

# --------------------------------------------------------------------------- data

# .conf files the platform itself defines. Anything else in default/ is a custom conf
# file and needs a reload trigger, SHC replication and a spec file.
STANDARD_CONFS = {
    "alert_actions", "app", "audit", "authentication", "authorize", "bookmarks", "checklist",
    "collections", "commands", "datamodels", "datatypesbnf", "default-mode", "deployment",
    "deploymentclient", "distsearch", "event_renderers", "eventdiscoverer", "eventtypes", "federated",
    "fields", "global-banner", "health", "indexes", "inputs", "instance.cfg", "limits", "literals",
    "macros", "messages", "metric_alerts", "metric_rollups", "multikv", "outputs", "passwords",
    "procmon-filters", "props", "pubsub", "restmap", "savedsearches", "searchbnf", "segmenters",
    "server", "serverclass", "source-classifier", "sourcetypes", "splunk-launch", "tags", "telemetry",
    "times", "transactiontypes", "transforms", "ui-prefs", "ui-tour", "user-prefs", "user-seed",
    "viewstates", "visualizations", "web-features", "web", "wmi", "workflow_actions", "workload_policy",
    "workload_pools", "workload_rules",
}
# Not allowed in an app that must pass Splunk Cloud vetting.
CLOUD_DENIED_CONFS = {
    "audit", "bookmarks", "checklist", "crawl", "datatypesbnf", "default-mode", "deployment",
    "deploymentclient", "eventdiscoverer", "event_renderers", "federated", "global-banner", "health",
    "instance.cfg", "limits", "literals", "messages", "metric_rollups", "outputs", "passwords",
    "procmon-filters", "pubsub", "segmenters", "serverclass", "source-classifier", "sourcetypes",
    "splunk-launch", "telemetry", "times", "ui-prefs", "ui-tour", "user-prefs", "user-seed",
    "viewstates", "wmi", "workload_policy", "workload_pools", "workload_rules",
}
DEFAULT_APP_IDS = {
    "alert_logevent", "alert_webhook", "appsbrowser", "audit_trail", "cloud_administration", "dmc",
    "introspection_generator_addon", "journald_input", "launcher", "learned", "legacy", "prometheus",
    "sample_app", "scsaudit", "search", "search_artifacts_helper", "splunk_archiver",
    "splunk_datapreview", "splunk-dashboard-studio", "splunk-visual-exporter", "splunk_gdi",
    "splunk_httpinput", "splunk_instrumentation", "splunk_internal_metrics", "splunk_metrics_workspace",
    "splunk_product_guidance", "splunk_monitoring_console", "SplunkDeploymentServerConfig",
    "SplunkForwarder", "SplunkLightForwarder", "splunk_rapid_diag", "splunk_secure_gateway",
    "user-prefs", "data_manager", "splunkclouduf", "splunk_instance_monitoring", "tos",
    "missioncontrol", "framework", "_cluster_admin", "_cluster",
}
WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}
SHADOWING_MODULES = {
    "builtins.py", "copyreg.py", "html.py", "http.py", "queue.py", "reprlib.py", "socketserver.py",
    "test.py", "tkinter.py", "winreg.py", "xmlrpc.py", "_dummy_thread.py", "_markupbase.py", "_thread.py",
}
BUILTIN_ROLES = {
    "admin", "sc_admin", "power", "user", "can_delete", "splunk-system-role", "ess_admin", "ess_analyst",
    "ess_user", "itoa_user", "itoa_analyst", "itoa_team_admin", "itoa_admin", "app-installer",
    "index-manager", "internal_ops_admin", "internal_monitoring",
}
FORBIDDEN_IMPORT_ROLES = {"admin", "sc_admin", "splunk-system-role", "app-installer", "index-manager",
                          "internal_ops_admin", "internal_monitoring"}
FORBIDDEN_CAPABILITIES = {"admin_all_objects", "change_authentication"}
CLOUD_DENIED_INPUTS = ("tcp://", "udp://", "splunktcp", "splunktcptoken://", "fschange:", "fifo://",
                       "remote_queue:", "SSL")
WINDOWS_INPUTS = ("perfmon://", "MonitorNoHandle://", "WinEventLog://", "admon://", "WinRegMon://",
                  "WinHostMon://", "WinPrintMon://", "WinNetMon://", "powershell2://", "powershell://")
ALLOWED_LOOKUP_SUFFIXES = (".csv", ".csv.default", ".csv.gz", ".csv.tgz", ".kmz")
ALLOWED_INDEX_KEYS = {"homePath", "coldPath", "thawedPath", "frozenTimePeriodInSecs", "disabled", "datatype",
                      "repFactor"}
VALID_TRIGGER_TYPES = {"simple", "access_endpoints", "http_get", "http_post"}
# SPL commands that write data, run code or send data out. Shipping them in searches,
# macros or dashboards deserves a deliberate decision and a mention in the docs.
RISKY_SPL = ("collect", "delete", "dump", "map", "mcollect", "meventcollect", "outputcsv", "outputlookup",
             "runshellscript", "script", "run", "sendalert", "sendemail", "tscollect")
SECRET_KEY_RE = re.compile(
    r"(?i)(pass(word|wd)?|secret|token|api[_-]?key|apikey|private[_-]?key|client[_-]?secret|auth[_-]?key|"
    r"access[_-]?key|session[_-]?key|bearer|credential)")
PLACEHOLDER_RE = re.compile(r"(?i)^(|<.*>|\$.*\$|\{\{.*\}\}|x{3,}|\*{3,}|changeme|change_me|your[_-].*|example|"
                            r"none|null|true|false|0|1|todo|redacted|placeholder|dummy|\.\.\.)$")
TOKEN_SHAPES = [
    (re.compile(r"AKIA[0-9A-Z]{16}"), "AWS access key id"),
    (re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----"), "private key block"),
    (re.compile(r"xox[baprs]-[0-9A-Za-z-]{10,}"), "Slack token"),
    (re.compile(r"gh[pousr]_[0-9A-Za-z]{30,}"), "GitHub token"),
    (re.compile(r"sk-[A-Za-z0-9_-]{20,}"), "API key (sk-...)"),
    (re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"), "JWT"),
    (re.compile(r"Splunk [0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"), "HEC token"),
]
VENDOR_DIR_NAMES = {"lib", "vendor", "vendored", "site-packages", "node_modules", "splunklib", "solnlib",
                    "splunktaucclib", "aob_py3", "aob_py2", "packages", "3rdparty", "third_party"}
TEXT_SUFFIXES = {".conf", ".meta", ".py", ".js", ".jsx", ".ts", ".tsx", ".xml", ".html", ".htm", ".json", ".sh",
                 ".bash", ".spec", ".txt", ".md", ".css", ".csv", ".yml", ".yaml", ".cfg", ".ini", ".path", ".bat",
                 ".ps1", ".cmd", ".mako"}
SEVERITY_ORDER = {"error": 0, "warn": 1, "info": 2}


# --------------------------------------------------------------------------- model

class Option:
    def __init__(self, value: str, line: int):
        self.value, self.line = value, line


class Stanza:
    def __init__(self, name: str, line: int):
        self.name, self.line = name, line
        self.options: dict[str, Option] = {}

    def get(self, key: str, default: str = "") -> str:
        option = self.options.get(key)
        return option.value if option else default

    def line_of(self, key: str) -> int:
        option = self.options.get(key)
        return option.line if option else self.line


class Conf:
    def __init__(self, path: Path):
        self.path = path
        self.stanzas: dict[str, Stanza] = {}
        self.problems: list[tuple[int, str]] = []


def parse_conf(path: Path) -> Conf:
    """Parse a Splunk .conf/.meta file and record what AppInspect's parser rejects."""
    conf = Conf(path)
    try:
        lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    except OSError as exc:
        conf.problems.append((0, f"cannot read file: {exc}"))
        return conf
    current: Stanza | None = None
    continued: Option | None = None
    for number, raw in enumerate(lines, 1):
        if continued is not None:
            piece = raw.rstrip("\r\n")
            if piece.endswith("\\"):
                continued.value += "\n" + piece[:-1]
            else:
                if re.search(r"\\[ \t]+$", piece):
                    conf.problems.append((number, "whitespace after the line-continuation backslash ends the value early"))
                continued.value += "\n" + piece
                continued = None
            continue
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("["):
            end = stripped.rfind("]")
            if end == -1:
                conf.problems.append((number, f"stanza header is not closed: {stripped[:60]}"))
                continue
            name = stripped[1:end]
            if name in conf.stanzas:
                conf.problems.append((number, f"duplicate stanza [{name}] (first at line {conf.stanzas[name].line})"))
                current = conf.stanzas[name]
            else:
                current = conf.stanzas[name] = Stanza(name, number)
            continue
        if "=" not in stripped:
            conf.problems.append((number, f"line is not a stanza, a 'key = value' setting or a comment: {stripped[:60]}"))
            continue
        key, _, value = raw.partition("=")
        key = key.strip()
        value = value.strip()
        if current is None:
            current = conf.stanzas.setdefault("default", Stanza("default", number))
        if key in current.options:
            conf.problems.append((number, f"duplicate setting '{key}' in [{current.name}] (first at line {current.options[key].line})"))
        option = Option(value, number)
        if raw.rstrip("\r\n").endswith("\\"):
            option.value = value[:-1].rstrip()
            continued = option
        elif re.search(r"\\[ \t]+$", raw):
            conf.problems.append((number, "whitespace after the line-continuation backslash ends the value early"))
        current.options[key] = option
    return conf


def truthy(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "t", "yes", "y", "on", "enabled"}


class Lint:
    def __init__(self, app_dir: Path, target: str, packaged: bool):
        self.app = app_dir
        self.target = target
        self.packaged = packaged
        self.findings: list[dict] = []
        self.app_id = ""
        self._confs: dict[str, Conf] = {}

    # -- reporting
    def add(self, rule: str, severity: str, path, line: int, message: str, fix: str = "", cloud_only: bool = False):
        if cloud_only and self.target != "cloud":
            severity = "info"
            message += " (Splunk Cloud requirement)"
        rel = str(path) if isinstance(path, str) else path.relative_to(self.app).as_posix() if path else ""
        finding = {"rule": rule, "severity": severity, "file": rel, "line": line, "message": message, "fix": fix}
        if finding not in self.findings:  # the same token twice on one line is one thing to fix
            self.findings.append(finding)

    # -- helpers
    def conf(self, name: str) -> Conf | None:
        if name not in self._confs:
            path = self.app / "default" / f"{name}.conf"
            self._confs[name] = parse_conf(path) if path.is_file() else None  # type: ignore[assignment]
        return self._confs[name]

    def bin_dirs(self) -> list[Path]:
        dirs = [self.app / "bin"]
        dirs += [d / "bin" for d in self.app.iterdir() if d.is_dir() and (d / "bin").is_dir() and d.name != "bin"]
        return [d for d in dirs if d.is_dir()]

    def script_exists(self, name: str) -> bool:
        return any((d / name).is_file() for d in self.bin_dirs())

    def files(self):
        for root, dirs, names in os.walk(self.app):
            dirs[:] = [d for d in dirs if d not in {".git", "node_modules", "__pycache__", ".venv"}]
            for name in names:
                yield Path(root) / name

    def is_vendored(self, path: Path) -> bool:
        parts = path.relative_to(self.app).parts
        if any(p in VENDOR_DIR_NAMES for p in parts[:-1]):
            return True
        return any(p.endswith((".dist-info", ".egg-info")) for p in parts)

    def read(self, path: Path, limit: int = 2_000_000) -> str:
        try:
            if path.stat().st_size > limit:
                return ""
            return path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""


# --------------------------------------------------------------------------- package structure

def check_package(lint: Lint) -> None:
    app = lint.app
    sev_ship = "error" if lint.packaged else "warn"
    if (app / "local").is_dir():
        lint.add("PKG002", sev_ship, app / "local", 0,
                 "local/ must not be shipped: it holds instance-specific overrides and would clobber the admin's own",
                 "move what you want to ship into default/; package_app.py leaves local/ out")
    if (app / "metadata" / "local.meta").is_file():
        lint.add("PKG003", sev_ship, app / "metadata" / "local.meta", 0,
                 "metadata/local.meta must not be shipped", "merge the permissions you need into metadata/default.meta")
    if (app / "users").is_dir():
        lint.add("PKG016", "error", app / "users", 0, "users/ directory does not belong in an app")
    if not any((app / name).is_file() for name in ("README.md", "README.txt", "README", "README.rst")):
        lint.add("PKG008", "warn", "", 0, "no README at the app root (Splunkbase requires one; support reads it first)",
                 "add README.md with purpose, requirements, install, configure, troubleshoot, support contact")
    for name in ("setup.xml",):
        for base in ("default", "local"):
            if (app / base / name).is_file():
                lint.add("PKG012", "error", app / base / name, 0,
                         "setup.xml is removed/prohibited; use a setup view ([ui] setup_view) instead")
    nav_dir = app / "default" / "data" / "ui" / "nav"
    if nav_dir.is_dir():
        for extra in nav_dir.iterdir():
            if extra.name != "default.xml":
                lint.add("PKG011", "error", extra, 0, "default/data/ui/nav may only contain default.xml", cloud_only=True)
    elif (app / "default" / "data" / "ui" / "views").is_dir():
        lint.add("PKG020", "warn", "", 0, "the app ships views but no default/data/ui/nav/default.xml navigation")
    meta_dir = app / "metadata"
    if meta_dir.is_dir():
        for extra in meta_dir.iterdir():
            if extra.suffix != ".meta":
                lint.add("PKG010", "error", extra, 0, "metadata/ may only contain .meta files", cloud_only=True)
    lookups = app / "lookups"
    if lookups.is_dir():
        for item in lookups.rglob("*"):
            if item.is_file() and not item.name.lower().endswith(ALLOWED_LOOKUP_SUFFIXES):
                lint.add("PKG009", "error", item, 0,
                         "lookups/ accepts only .csv, .csv.gz, .csv.tgz, .kmz files", cloud_only=True)
    default_dir = app / "default"
    if default_dir.is_dir():
        for conf_path in default_dir.glob("*.conf"):
            if conf_path.stem in CLOUD_DENIED_CONFS:
                lint.add("PKG014", "error", conf_path, 0,
                         f"{conf_path.name} is not allowed in apps for Splunk Cloud (system-wide or deployment-level setting)",
                         "remove it; leave that decision to the platform administrator", cloud_only=True)
    hidden, compiled = [], []
    for path in lint.files():
        rel = path.relative_to(app)
        parts = rel.parts
        name = path.name
        in_code_tree = parts[0] in {"bin", "lib"} or (len(parts) > 1 and parts[1] == "bin")
        if any(p.startswith(".") for p in parts) or "__MACOSX" in parts or name in {"Thumbs.db", "desktop.ini"}:
            if not (in_code_tree and not name.startswith("._") and name not in {".DS_Store", ".lock"}):
                hidden.append(rel.as_posix())
        if name.endswith((".pyc", ".pyo")):
            compiled.append(rel.as_posix())
        if path.is_symlink():
            target = path.resolve()
            if app.resolve() not in target.parents:
                lint.add("PKG004", "error", path, 0, f"symlink points outside the app: -> {target}")
            else:
                lint.add("PKG004", "warn", path, 0, "symlink inside the app; ship a real file instead")
            continue
        if name.lower().endswith((".tgz", ".tar.gz", ".tar", ".spl", ".zip", ".7z", ".rar")):
            lint.add("PKG005", "error", path, 0, "nested archive: not valid for Splunk Cloud self-service install",
                     cloud_only=True)
        if " " in name and (name.endswith(".conf") or "data/ui" in rel.as_posix()):
            lint.add("PKG007", "error", path, 0, "file name contains a space; Splunk does not load such conf/view files")
        if name == "app.conf" and len(parts) > 2 and parts[-2] == "default":
            lint.add("PKG005", "error", path, 0, "nested app (a second default/app.conf): ship each app separately",
                     cloud_only=True)
        if os.name != "nt" and path.is_file():
            mode = path.stat().st_mode
            executable = bool(mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH))
            if executable and parts[0] != "bin" and parts[:2] != ("appserver", "controllers") and not in_code_tree:
                lint.add("PKG006", sev_ship, path, 0, "execute permission on a file outside bin/",
                         "chmod 644 (package_app.py normalises modes)")
            if mode & stat.S_IWOTH and lint.packaged:
                lint.add("PKG006", "error", path, 0, "world-writable file")
        kind = binary_kind(path) if path.is_file() else ""
        if kind == "windows" or name.lower().endswith((".exe", ".dll", ".msi")):
            lint.add("PKG017", "warn", path, 0,
                     "Windows binary: will not run on Splunk Cloud; Splunkbase requires binary content to be "
                     "what it purports to be, so keep its source or build recipe for review")
        elif kind == "macos":
            # typical cause: dependencies installed on a Mac and vendored as they came
            lint.add("PKG017", "error" if lint.target == "cloud" else "warn", path, 0,
                     "macOS binary: it cannot be loaded on Linux, which is what Splunk Cloud and almost every "
                     "production instance runs",
                     "install the dependency for the target platform (pip --platform manylinux2014_x86_64 "
                     "--only-binary=:all:) or build the package on Linux; prefer a pure-Python version")
        if parts[0] == "bin" and len(parts) == 2 and name in SHADOWING_MODULES:
            lint.add("PKG019", "error", path, 0,
                     f"bin/{name} shadows a Python standard-library module and gets imported instead of it",
                     "rename the file, e.g. prefix it with the app id")
        if path.suffix.lower() in TEXT_SUFFIXES and not lint.is_vendored(path):
            text = lint.read(path, 1_000_000)
            if text and re.search(r"^<<<<<<< ", text, re.M) and re.search(r"^>>>>>>> ", text, re.M):
                lint.add("PKG013", "error", path, 0, "unresolved Git merge conflict markers")
    if hidden:
        lint.add("PKG018", sev_ship, hidden[0], 0,
                 f"{len(hidden)} hidden/OS file(s), e.g. {', '.join(hidden[:4])}",
                 "package_app.py drops them; never tar the working directory by hand on macOS")
    if compiled:
        lint.add("PKG018", sev_ship, compiled[0], 0, f"{len(compiled)} compiled Python file(s) (.pyc/.pyo)",
                 "delete __pycache__; package_app.py drops them")
    static = app / "static"
    for icon, size in (("appIcon.png", (36, 36)), ("appIcon_2x.png", (72, 72)),
                       ("appIconAlt.png", (36, 36)), ("appIconAlt_2x.png", (72, 72))):
        path = static / icon
        if not path.is_file():
            if icon == "appIcon.png":
                lint.add("PKG015", "warn", "", 0, "static/appIcon.png (36x36 PNG) is missing; Splunkbase expects an app icon")
            continue
        dims = png_size(path)
        if dims and dims != size:
            lint.add("PKG015", "warn", path, 0, f"{icon} is {dims[0]}x{dims[1]}, expected {size[0]}x{size[1]}")


def png_size(path: Path):
    try:
        with path.open("rb") as handle:
            head = handle.read(24)
        if head[:8] != b"\x89PNG\r\n\x1a\n":
            return None
        return struct.unpack(">II", head[16:24])
    except OSError:
        return None


# --------------------------------------------------------------------------- app.conf / meta

def check_app_conf(lint: Lint) -> None:
    conf = lint.conf("app")
    path = lint.app / "default" / "app.conf"
    if conf is None:
        lint.add("PKG001", "error", "", 0, "default/app.conf is missing: this is not a Splunk app")
        return
    package = conf.stanzas.get("package")
    launcher = conf.stanzas.get("launcher")
    ident = conf.stanzas.get("id")
    ui = conf.stanzas.get("ui")
    install = conf.stanzas.get("install")
    triggers = conf.stanzas.get("triggers")

    app_id = package.get("id") if package else ""
    lint.app_id = app_id or (ident.get("name") if ident else "") or lint.app.name
    if not app_id:
        lint.add("APP001", "error", path, package.line if package else 0,
                 "[package] id is missing; it must equal the app folder name and is what Splunkbase and upgrades key on")
    else:
        if not re.match(r"^[A-Za-z0-9_.\-]+$", app_id) or app_id.endswith(".") or app_id[0].isdigit() \
                or app_id.upper() in WINDOWS_RESERVED:
            lint.add("APP001", "error", path, package.line_of("id"),
                     f"[package] id '{app_id}' is invalid: letters, digits, '.', '_', '-' only; no leading digit; no trailing dot")
        if app_id in DEFAULT_APP_IDS:
            lint.add("APP009", "error", path, package.line_of("id"), f"[package] id '{app_id}' collides with a built-in Splunk app")
        if not lint.packaged and lint.app.name != app_id:
            lint.add("APP001", "warn", path, package.line_of("id"),
                     f"folder name '{lint.app.name}' differs from [package] id '{app_id}'; the installed folder must be named after the id",
                     "package_app.py names the archive root after the id")
        if lint.packaged and lint.app.name != app_id:
            lint.add("APP001", "error", path, package.line_of("id"),
                     f"archive root '{lint.app.name}' does not match [package] id '{app_id}'")
        if "." in app_id:
            lint.add("APP001", "warn", path, package.line_of("id"), "avoid '.' in the app id: Splunk Web cannot create such a folder name")
    version = launcher.get("version") if launcher else ""
    if not version:
        lint.add("APP003", "error", path, launcher.line if launcher else 0, "[launcher] version is missing")
    elif not re.match(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.\-]+)?$", version):
        lint.add("APP003", "error", path, launcher.line_of("version"),
                 f"version '{version}' is not Major.Minor.Revision (semantic versioning)")
    if ident:
        if app_id and ident.get("name") and ident.get("name") != app_id:
            lint.add("APP002", "error", path, ident.line_of("name"), "[id] name must equal [package] id")
        if version and ident.get("version") and ident.get("version") != version:
            lint.add("APP002", "error", path, ident.line_of("version"), "[id] version must equal [launcher] version")
    else:
        lint.add("APP002", "warn", path, 0, "[id] stanza (name, version) is missing; the Cloud-ready guidelines list it as mandatory",
                 cloud_only=True)
    if launcher:
        description = launcher.get("description")
        if not description:
            lint.add("APP004", "warn", path, launcher.line, "[launcher] description is missing (required by Splunkbase)")
        elif len(description) > 200:
            lint.add("APP004", "warn", path, launcher.line_of("description"), "[launcher] description is longer than 200 characters")
        if not launcher.get("author"):
            lint.add("APP004", "warn", path, launcher.line, "[launcher] author is missing (required by Splunkbase)")
    label = ui.get("label") if ui else ""
    if not label or not 5 <= len(label) <= 80:
        lint.add("APP005", "error", path, ui.line_of("label") if ui else 0,
                 "[ui] label is required and must be 5 to 80 characters long")
    if install:
        if truthy(install.get("is_configured")):
            lint.add("APP006", "error", path, install.line_of("is_configured"),
                     "is_configured must be false in default/: Splunk sets it after the user completes setup")
        if truthy(install.get("state_change_requires_restart")):
            lint.add("APP006", "error", path, install.line_of("state_change_requires_restart"),
                     "state_change_requires_restart must not be enabled; apps must not force a restart")
        for key in ("install_source_checksum", "install_source_local_checksum"):
            if key in install.options:
                lint.add("APP006", "error", path, install.line_of(key), f"{key} is written by Splunk; remove it")
        build = install.get("build")
        if build and re.search(r"<@|@>|\{\{|\}\}|@@|\$\{", build):
            # a build-time placeholder in a source tree (UCC, @splunk/create, CI): judge the built package instead
            lint.add("APP006", "info", path, install.line_of("build"),
                     f"[install] build is a template placeholder ({build}); check that the built package holds a number")
        elif build and not re.match(r"^[1-9]\d*$", build):
            lint.add("APP006", "warn", path, install.line_of("build"), "[install] build must be a positive integer")
    if not install or not install.get("build"):
        lint.add("APP006", "warn", path, 0,
                 "[install] build is missing; bump it with every release so browsers drop cached static assets")
    custom = sorted(p.stem for p in (lint.app / "default").glob("*.conf") if p.stem not in STANDARD_CONFS)
    trigger_opts = triggers.options if triggers else {}
    server = lint.conf("server")
    shc = server.stanzas.get("shclustering") if server else None
    for name in custom:
        key = f"reload.{name}"
        if key not in trigger_opts:
            lint.add("APP007", "error", path, triggers.line if triggers else 0,
                     f"custom conf file {name}.conf has no reload trigger; every change to it will demand a restart",
                     f"add '{key} = simple' under [triggers] in app.conf", cloud_only=True)
        if not shc or not truthy(shc.get(f"conf_replication_include.{name}")):
            lint.add("APP008", "error", lint.app / "default" / f"{name}.conf", 0,
                     f"custom conf file {name}.conf is not replicated across a search head cluster",
                     f"add 'conf_replication_include.{name} = true' under [shclustering] in default/server.conf",
                     cloud_only=True)
        if not (lint.app / "README" / f"{name}.conf.spec").is_file():
            lint.add("APP011", "warn", lint.app / "default" / f"{name}.conf", 0,
                     f"README/{name}.conf.spec is missing; without it `splunk btool check` reports every setting as invalid")
    for key, option in trigger_opts.items():
        if not key.startswith("reload."):
            continue
        conf_name = key[len("reload."):]
        kind = option.value.split(None, 1)[0] if option.value.strip() else ""
        if conf_name in STANDARD_CONFS and conf_name != "passwords":
            # AppInspect (check_for_trigger_stanza) accepts reload.passwords, fails a Splunk conf whose
            # object type is exported in default.meta, and only warns otherwise.
            meta_path = lint.app / "metadata" / "default.meta"
            meta = parse_conf(meta_path).stanzas if meta_path.is_file() else {}
            scope = meta.get(conf_name) or meta.get("") or meta.get("default")
            exported = bool(scope) and scope.get("export").strip() == "system"
            lint.add("APP007", "error" if exported else "warn", path, option.line,
                     f"{key}: reload triggers are for the app's own conf files, not for Splunk's {conf_name}.conf"
                     + (" (and the object type is exported, which AppInspect fails)" if exported else ""))
        if kind not in VALID_TRIGGER_TYPES:
            lint.add("APP007", "error", path, option.line,
                     f"{key} = {option.value!r}: use simple, access_endpoints <url>, http_get <url> or http_post <url> "
                     "('never' forces restarts, 'rest_endpoints' is reserved)")


def parse_access(value: str):
    read = re.search(r"read\s*:\s*\[([^\]]*)\]", value)
    write = re.search(r"write\s*:\s*\[([^\]]*)\]", value)
    split = lambda m: [r.strip() for r in m.group(1).split(",") if r.strip()] if m else None  # noqa: E731
    return split(read), split(write)


def check_meta(lint: Lint) -> None:
    path = lint.app / "metadata" / "default.meta"
    if not path.is_file():
        lint.add("META001", "error", "", 0, "metadata/default.meta is missing: without it nothing defines who may write to the app",
                 "add '[]' with 'access = read : [ * ], write : [ admin, sc_admin ]' and 'export = none'")
        return
    conf = parse_conf(path)
    for line, problem in conf.problems:
        lint.add("CONF001", "error", path, line, problem)
    root = conf.stanzas.get("")
    if root is None or "access" not in root.options:
        lint.add("META001", "error", path, 0, "default.meta has no '[]' stanza with an access setting (global write access undefined)")
    else:
        _, write = parse_access(root.get("access"))
        if write is None or not write:
            lint.add("META001", "error", path, root.line_of("access"), "global access does not name any role with write permission")
        elif "*" in write:
            lint.add("META001", "error", path, root.line_of("access"),
                     "write : [ * ] lets every authenticated user modify the app's knowledge objects",
                     "restrict to admin, sc_admin (and power if intended)")
        elif "sc_admin" not in write and "admin" in write:
            lint.add("META005", "warn", path, root.line_of("access"),
                     "write access should include sc_admin so Splunk Cloud administrators can manage the app", cloud_only=True)
        if root.get("export").lower() == "system":
            lint.add("META003", "warn", path, root.line_of("export"),
                     "'[] export = system' shares every object globally and invites collisions with other apps",
                     "set '[] export = none' and export only what other apps need, stanza by stanza")
    for name, stanza in conf.stanzas.items():
        export = stanza.options.get("export")
        if export and export.value not in {"system", "none"}:
            lint.add("META002", "error", path, export.line,
                     f"export = {export.value!r}: only lowercase 'system' or 'none' is honoured; other spellings are silently ignored")
        if name.split("/")[0] == "savedsearches" and export and export.value == "system":
            lint.add("META004", "warn", path, export.line, "saved searches should not be exported globally (keep export = none)")
        access = stanza.options.get("access")
        if access:
            read, write = parse_access(access.value)
            if read is None and write is None:
                lint.add("META006", "error", path, access.line,
                         f"cannot parse access = {access.value!r}; expected 'read : [ role, ... ], write : [ role, ... ]'")
            if name.split("/")[0] in {"passwords", "collections", "restmap"} and read and "*" in read:
                lint.add("SEC014", "info", path, access.line,
                         f"[{name}] is readable by every role; confirm that is intended for {name.split('/')[0]}")


# --------------------------------------------------------------------------- generic conf rules

def check_confs(lint: Lint) -> None:
    default_dir = lint.app / "default"
    if not default_dir.is_dir():
        return
    for conf_path in sorted(default_dir.glob("*.conf")):
        conf = lint.conf(conf_path.stem) or parse_conf(conf_path)
        for line, problem in conf.problems:
            lint.add("CONF001", "error", conf_path, line, problem)
        if conf_path.stem in STANDARD_CONFS and conf_path.stem != "savedsearches" and "default" in conf.stanzas:
            lint.add("CONF002", "error", conf_path, conf.stanzas["default"].line,
                     "[default] stanza (or settings above the first stanza) in a standard conf file changes behaviour for every app")
        for stanza in conf.stanzas.values():
            for key, option in stanza.options.items():
                value = option.value
                if re.search(r"(^|[\s=,;])(/etc/|/opt/|/usr/|/home/|/var/(?!log/splunk)|[A-Za-z]:\\\\)", value) \
                        and "$SPLUNK_HOME" not in value and conf_path.stem not in {"savedsearches", "macros", "props", "transforms"}:
                    lint.add("CONF003", "warn", conf_path, option.line,
                             f"{key} holds a hard-coded absolute path; it will not exist on another host or on Splunk Cloud",
                             "use a path relative to the app or $SPLUNK_HOME")
                if "../" in value and conf_path.stem in {"inputs", "commands", "restmap", "alert_actions", "transforms"}:
                    lint.add("CONF003", "warn", conf_path, option.line, f"{key} reaches outside the app with '../'")

    server = lint.conf("server")
    if server:
        for name, stanza in server.stanzas.items():
            for key, option in stanza.options.items():
                ok = (name == "shclustering" and key.startswith("conf_replication_include.")) or \
                     (name == "diag" and key.startswith("EXCLUDE-"))
                if not ok:
                    lint.add("CONF004", "error", server.path, option.line,
                             f"server.conf in an app may only set [shclustering] conf_replication_include.* and [diag] EXCLUDE-*; found [{name}] {key}",
                             cloud_only=True)
    web = lint.conf("web")
    if web:
        for name, stanza in web.stanzas.items():
            if not name.startswith(("expose:", "endpoint:")):
                lint.add("CONF005", "error", web.path, stanza.line,
                         f"web.conf in an app may only contain [expose:*] and [endpoint:*] stanzas; found [{name}]", cloud_only=True)
            if name.startswith("expose:"):
                for key, option in stanza.options.items():
                    if key not in {"pattern", "methods"}:
                        lint.add("CONF005", "error", web.path, option.line, f"[{name}] may only set pattern and methods", cloud_only=True)
                pattern = stanza.get("pattern")
                if pattern in {"*", "**", "/*"} or pattern.startswith("*"):
                    lint.add("SEC013", "warn", web.path, stanza.line_of("pattern"),
                             f"[{name}] pattern = {pattern} exposes far more of splunkd through Splunk Web than this app owns")
            if name.startswith("endpoint:"):
                lint.add("CONF005", "warn", web.path, stanza.line,
                         "custom CherryPy controllers are being phased out (AppInspect check_cherrypy_controllers); use a REST handler + [expose:]")
    authorize = lint.conf("authorize")
    if authorize:
        for name, stanza in authorize.stanzas.items():
            if name == "tokens_auth":
                lint.add("CONF006", "error", authorize.path, stanza.line, "[tokens_auth] must not be set by an app", cloud_only=True)
            if name == "commands:user_configurable":
                lint.add("CONF006", "error", authorize.path, stanza.line, "[commands:user_configurable] is prohibited", cloud_only=True)
            if name.startswith("role_"):
                role = name[len("role_"):]
                if role in BUILTIN_ROLES:
                    lint.add("CONF006", "error", authorize.path, stanza.line,
                             f"do not modify the built-in role '{role}'; define an app-specific role instead", cloud_only=True)
                elif lint.app_id and not role.lower().startswith(re.sub(r"[^a-z0-9]", "_", lint.app_id.lower())[:6]):
                    lint.add("CONF007", "info", authorize.path, stanza.line,
                             f"role '{role}' is not namespaced with the app id; role names are global")
                imports = {r.strip() for r in stanza.get("importRoles").split(";") if r.strip()}
                bad = imports & FORBIDDEN_IMPORT_ROLES
                if bad:
                    lint.add("CONF006", "error", authorize.path, stanza.line_of("importRoles"),
                             f"role '{role}' inherits from {sorted(bad)}: privilege escalation", cloud_only=True)
                for cap in FORBIDDEN_CAPABILITIES:
                    if truthy(stanza.get(cap)) or stanza.get(cap).lower() == "enabled":
                        lint.add("CONF006", "error", authorize.path, stanza.line_of(cap),
                                 f"role '{role}' grants {cap}: excessive administrative permission", cloud_only=True)
                if "list_storage_passwords" in stanza.options and stanza.get("list_storage_passwords").lower() == "enabled":
                    lint.add("SEC014", "warn", authorize.path, stanza.line_of("list_storage_passwords"),
                             f"role '{role}' grants list_storage_passwords: its users can read every secret visible to them in clear text")
                for key in ("deleteIndexesAllowed", "srchIndexesAllowed"):
                    if key == "deleteIndexesAllowed" and re.search(r"(^|;)\s*(\*|_\*|_internal|_audit)", stanza.get(key)):
                        lint.add("CONF006", "error", authorize.path, stanza.line_of(key),
                                 f"role '{role}' may delete from internal indexes", cloud_only=True)
    indexes = lint.conf("indexes")
    if indexes:
        lint.add("CONF008", "info", indexes.path, 0,
                 "indexes.conf ships in the app: index creation is normally the administrator's call; document it")
        for name, stanza in indexes.stanzas.items():
            if name.startswith(("volume:", "provider", "default")) or name in {"main", "summary", "history", "splunklogger"} \
                    or name.startswith("_"):
                lint.add("CONF008", "error", indexes.path, stanza.line, f"[{name}]: do not declare volumes or touch built-in indexes",
                         cloud_only=True)
                continue
            if not re.match(r"^[a-z0-9][a-z0-9_\-]*$", name) or "kvstore" in name:
                lint.add("CONF008", "error", indexes.path, stanza.line,
                         f"index name '{name}' must be lowercase letters, digits, '_' or '-', not starting with '_' or '-'")
            for key, option in stanza.options.items():
                if key not in ALLOWED_INDEX_KEYS:
                    lint.add("CONF008", "error", indexes.path, option.line,
                             f"[{name}] {key} is not allowed; only {', '.join(sorted(ALLOWED_INDEX_KEYS))}", cloud_only=True)
                if key in {"homePath", "coldPath", "thawedPath"} and not option.value.startswith("$SPLUNK_DB"):
                    lint.add("CONF008", "error", indexes.path, option.line, f"[{name}] {key} must start with $SPLUNK_DB")
    collections = lint.conf("collections")
    if collections:
        for name, stanza in collections.stanzas.items():
            for key, option in stanza.options.items():
                if key.startswith("field.") and option.value.strip() == "boolean":
                    lint.add("CONF009", "error", collections.path, option.line, f"[{name}] {key} = boolean: the type is spelled 'bool'")
    datamodels = lint.conf("datamodels")
    if datamodels:
        for name, stanza in datamodels.stanzas.items():
            if truthy(stanza.get("acceleration")):
                lint.add("CONF010", "error", datamodels.path, stanza.line_of("acceleration"),
                         f"data model '{name}' ships with acceleration enabled; ship it off and document how to enable it",
                         cloud_only=True)
    workflow = lint.conf("workflow_actions")
    if workflow:
        for name, stanza in workflow.stanzas.items():
            uri = stanza.get("link.uri")
            if uri.startswith("http://") and not re.match(r"http://(localhost|127\.0\.0\.1)", uri):
                lint.add("CONF011", "error", workflow.path, stanza.line_of("link.uri"), f"[{name}] link.uri must use https for external links")
    props = lint.conf("props")
    if props:
        app_token = re.sub(r"[^a-z0-9]", "", (lint.app_id or "").lower())
        for name, stanza in props.stanzas.items():
            if name.startswith("source::"):
                # a source pattern applies to every matching file on the instance, whichever app indexed it
                pattern = name[len("source::"):]
                fixed = "".join(re.findall(r"[a-z0-9]+", pattern.lower()))
                if pattern.startswith(("...", "*")) and app_token and app_token not in fixed:
                    lint.add("CONF014", "warn", props.path, stanza.line,
                             f"[{name}] matches files by a loose path pattern that does not contain the app id: "
                             "it also applies to other apps' data whose path happens to match",
                             "narrow the pattern to this app's own files, or assign the sourcetype where the data is collected")
            if name.startswith(("source::", "host::", "rule::", "delayedrule::", "(?")):
                continue
            if "INDEXED_EXTRACTIONS" in stanza.options and (stanza.get("KV_MODE") or "auto").strip().lower() != "none":
                lint.add("CONF014", "warn", props.path, stanza.line_of("INDEXED_EXTRACTIONS"),
                         f"[{name}] uses INDEXED_EXTRACTIONS without KV_MODE = none: the fields are extracted again at "
                         "search time and every value shows up twice",
                         "add KV_MODE = none (and drop AUTO_KV_JSON) on the search head")
            if re.search(r"[<>?&#\[\]/]|::", name):
                lint.add("CONF012", "error", props.path, stanza.line,
                         f"sourcetype '{name}' contains a character that makes it unusable in Splunk Web (<>?&#[]/ or ::)")
            for key, option in stanza.options.items():
                if key.startswith("INGEST_EVAL") and "lookup(" in option.value:
                    lint.add("CONF012", "error", props.path, option.line, "lookup() inside INGEST_EVAL is not available on Splunk Cloud",
                             cloud_only=True)
            index_time = {"LINE_BREAKER", "TIME_FORMAT", "TIME_PREFIX", "SHOULD_LINEMERGE", "TRUNCATE", "MAX_TIMESTAMP_LOOKAHEAD"}
            if index_time & set(stanza.options) and truthy(stanza.get("SHOULD_LINEMERGE", "true")) and "LINE_BREAKER" in stanza.options:
                lint.add("CONF013", "warn", props.path, stanza.line,
                         f"[{name}] sets LINE_BREAKER but leaves SHOULD_LINEMERGE true; set SHOULD_LINEMERGE = false")


# --------------------------------------------------------------------------- extension points

def python_required(lint: Lint, conf: Conf, stanza: Stanza, what: str, require_legacy: bool = True) -> None:
    if "python.required" not in stanza.options:
        lint.add("EXT001", "error", conf.path, stanza.line,
                 f"{what} [{stanza.name}] does not set python.required; from Splunk 10.2 this is how the interpreter is chosen "
                 "and AppInspect fails without it", "add e.g. 'python.required = 3.13' (list every version you tested: '3.9, 3.13')")
    else:
        value = stanza.get("python.required")
        if not re.match(r"^\s*3\.\d+(\s*,\s*3\.\d+)*\s*$", value):
            lint.add("EXT001", "error", conf.path, stanza.line_of("python.required"),
                     f"python.required = {value!r}: expected a comma-separated list such as '3.9, 3.13'")
    if require_legacy and "python.version" not in stanza.options:
        lint.add("EXT002", "warn", conf.path, stanza.line,
                 f"{what} [{stanza.name}] does not set python.version; Splunk 10.1 and older ignore python.required, "
                 "and AppInspect still checks for python.version = python3", "add 'python.version = python3' next to python.required")
    elif stanza.get("python.version") and stanza.get("python.version") not in {"python3", "latest"} \
            and not stanza.get("python.version").startswith("python3"):
        lint.add("EXT002", "error", conf.path, stanza.line_of("python.version"), "python.version must be python3 (Python 2 is gone)")


def check_extensions(lint: Lint) -> None:
    app = lint.app
    # ---- commands.conf
    commands = lint.conf("commands")
    if commands:
        for name, stanza in commands.stanzas.items():
            if name == "default":
                continue
            if not re.match(r"^[A-Za-z0-9]+$", name):
                lint.add("EXT010", "error", commands.path, stanza.line,
                         f"search command '{name}': SPL cuts a command name at the first non-alphanumeric character, "
                         "so this command can never be called", "use letters and digits only, e.g. '" + re.sub(r"[^A-Za-z0-9]", "", name).lower() + "'")
            elif name != name.lower():
                lint.add("EXT010", "warn", commands.path, stanza.line, f"search command '{name}': use lowercase; SPL lowercases command names")
            filename = stanza.get("filename") or f"{name}.py"
            if not lint.script_exists(filename):
                lint.add("EXT011", "error", commands.path, stanza.line, f"[{name}] script bin/{filename} does not exist")
            if filename.endswith(".py"):
                python_required(lint, commands, stanza, "search command")
                if not truthy(stanza.get("chunked")):
                    lint.add("EXT012", "warn", commands.path, stanza.line,
                             f"[{name}] does not set chunked = true; splunklib.searchcommands only speaks the chunked (v2) protocol")
            if filename.endswith(".js"):
                lint.add("EXT013", "error", commands.path, stanza.line, f"[{name}] runs a JavaScript script; the bundled Node.js is removed in Splunk 10")
            if lint.app_id and not name.lower().startswith(re.sub(r"[^a-z0-9]", "", lint.app_id.lower())[:4]):
                lint.add("EXT014", "info", commands.path, stanza.line,
                         f"search command '{name}' is not prefixed with the app name; command names are global once exported")
    # ---- restmap.conf
    restmap = lint.conf("restmap")
    if restmap:
        for name, stanza in restmap.stanzas.items():
            if name.startswith("script:"):
                handler = stanza.get("handler")
                script = stanza.get("script") or (handler.split(".")[0] + ".py" if handler else "")
                if script and not lint.script_exists(script):
                    lint.add("EXT020", "error", restmap.path, stanza.line, f"[{name}] handler script bin/{script} does not exist")
                if stanza.get("scripttype") == "persist" and "script" not in stanza.options:
                    lint.add("EXT021", "error", restmap.path, stanza.line,
                             f"[{name}] scripttype = persist needs an explicit 'script = <file>.py'; without it the endpoint answers 404")
                python_required(lint, restmap, stanza, "REST handler")
                if "requireAuthentication" in stanza.options and not truthy(stanza.get("requireAuthentication")):
                    lint.add("SEC013", "error", restmap.path, stanza.line_of("requireAuthentication"),
                             f"[{name}] requireAuthentication = false exposes the endpoint to unauthenticated callers")
                open_to_all = not any(k == "capability" or k.startswith("capability.") for k in stanza.options)
                if open_to_all and truthy(stanza.get("passSystemAuth")):
                    lint.add("SEC013", "error", restmap.path, stanza.line,
                             f"[{name}] has no capability requirement and passSystemAuth = true: every authenticated user can call "
                             "it, and the handler holds a system-level token while it serves them",
                             "require a capability, set passSystemAuth = false and act with the caller's token; "
                             "if the handler checks the caller itself, show where")
                elif open_to_all:
                    lint.add("SEC013", "warn", restmap.path, stanza.line,
                             f"[{name}] has no capability requirement: every authenticated user, including the lowest role, can call it",
                             "add 'capability = <app_capability>' (or capability.post = ...) and define the capability in authorize.conf")
                elif truthy(stanza.get("passSystemAuth")):
                    lint.add("SEC013", "warn", restmap.path, stanza.line_of("passSystemAuth"),
                             f"[{name}] passSystemAuth = true hands the handler a system-level token; "
                             "any caller then acts with system privileges unless the handler authorises them itself")
                match = stanza.get("match")
                if match and not match.startswith("/"):
                    lint.add("EXT022", "warn", restmap.path, stanza.line_of("match"), f"[{name}] match should start with '/'")
            if name.startswith("admin_external:"):
                handler_file = stanza.get("handlerfile")
                if handler_file and not lint.script_exists(handler_file):
                    lint.add("EXT020", "error", restmap.path, stanza.line, f"[{name}] handlerfile bin/{handler_file} does not exist")
                python_required(lint, restmap, stanza, "EAI handler")
                short = name.split(":", 1)[1]
                if not any(s.startswith("admin:") and short in [m.strip() for m in st.get("members").split(",")]
                           for s, st in restmap.stanzas.items()):
                    lint.add("EXT023", "error", restmap.path, stanza.line,
                             f"[{name}] is not listed in the members of any [admin:<name>] stanza, so it is never exposed")
            if name.startswith("admin:"):
                app_token = re.sub(r"[^a-z0-9]", "", (lint.app_id or "").lower())
                at_root = (stanza.get("match") or "").strip() == "/"
                for member in [m.strip() for m in (stanza.get("members") or "").split(",") if m.strip()]:
                    if f"admin_external:{member}" not in restmap.stanzas:
                        lint.add("EXT025", "warn", restmap.path, stanza.line,
                                 f"[{name}] lists the member '{member}', but no [admin_external:{member}] stanza defines it: "
                                 "the entry registers nothing",
                                 "remove the [admin:...] stanza, or add the handler it refers to")
                    # match = / is the usual EAI layout; the member name is then the only namespace
                    if at_root and app_token and app_token not in re.sub(r"[^a-z0-9]", "", member.lower()):
                        lint.add("EXT025", "warn", restmap.path, stanza.line_of("match"),
                                 f"[{name}] puts '{member}' directly under /services without the app id in its name; "
                                 "that namespace is shared by every app",
                                 "prefix the member with the app id")
            if name.startswith("script:"):
                extras = [k for k in ("passHttpHeaders", "passHttpCookies") if truthy(stanza.get(k))]
                if extras:
                    lint.add("SEC013", "info", restmap.path, stanza.line,
                             f"[{name}] sets {' and '.join(extras)}: the handler then receives session cookies and headers; "
                             "turn on only what the code reads and never log or echo the request")
        exposed = lint.conf("web")
        patterns = [s.get("pattern") for n, s in exposed.stanzas.items() if n.startswith("expose:")] if exposed else []
        expose_res = [expose_regex(p) for p in patterns if p]
        endpoints: list[tuple[str, int]] = []               # (path without the leading slash, line)
        for name, stanza in restmap.stanzas.items():
            path = (stanza.get("match") or "").strip("/")
            if not path:
                continue
            if name.startswith("script:"):
                endpoints.append((path, stanza.line))
            elif name.startswith("admin:"):
                for member in [m.strip() for m in (stanza.get("members") or "").split(",") if m.strip()]:
                    endpoints.append((f"{path}/{member}", stanza.line))
        unexposed = [(path, line) for path, line in endpoints if not any(rx.match(path) for rx in expose_res)]
        if unexposed:
            # an endpoint that the app's own browser code calls must be exposed, or the call answers 404
            browser_code = ""
            for folder, glob in ((app / "appserver" / "static", "*.js"), (app / "default" / "data" / "ui" / "views", "*.xml")):
                if folder.is_dir():
                    for source in sorted(folder.rglob(glob)):
                        if source.is_file() and source.stat().st_size < 5_000_000:
                            browser_code += lint.read(source) + "\n"
            called = [(path, line) for path, line in unexposed if path in browser_code]
            for path, line in called:
                lint.add("EXT024", "warn", restmap.path, line,
                         f"browser code refers to '{path}', but no [expose:...] stanza in web.conf covers it: "
                         "through Splunk Web the call answers 404 even when the endpoint works on port 8089",
                         f"add [expose:<name>] with 'pattern = {path}' and the HTTP methods the code uses to default/web.conf")
            if not called and not patterns and (app / "appserver").is_dir():
                lint.add("EXT024", "info", restmap.path, 0,
                         "REST endpoints are defined but none is exposed in web.conf; browser code can only reach them through [expose:*]")
    # ---- alert_actions.conf
    alerts = lint.conf("alert_actions")
    if alerts:
        for name, stanza in alerts.stanzas.items():
            if name == "default" or not truthy(stanza.get("is_custom")):
                continue
            command = stanza.get("alert.execute.cmd") or f"{name}.py"
            if command.endswith(".path"):
                lint.add("EXT030", "error", alerts.path, stanza.line_of("alert.execute.cmd"),
                         f"[{name}] alert.execute.cmd points to a .path file, which is prohibited", cloud_only=True)
            elif not lint.script_exists(command):
                lint.add("EXT030", "error", alerts.path, stanza.line, f"[{name}] executable bin/{command} does not exist")
            fmt = stanza.get("payload_format")
            if fmt and fmt not in {"xml", "json"}:
                lint.add("EXT031", "error", alerts.path, stanza.line_of("payload_format"), f"[{name}] payload_format must be xml or json")
            if command.endswith(".py"):
                python_required(lint, alerts, stanza, "alert action")
            if not (app / "default" / "data" / "ui" / "alerts" / f"{name}.html").is_file():
                lint.add("EXT032", "warn", alerts.path, stanza.line, f"[{name}] has no default/data/ui/alerts/{name}.html configuration form")
            if not (app / "README" / "alert_actions.conf.spec").is_file():
                lint.add("EXT033", "warn", alerts.path, stanza.line, "README/alert_actions.conf.spec is missing for the custom alert action")
    # ---- inputs.conf + README/inputs.conf.spec
    spec_path = app / "README" / "inputs.conf.spec"
    schemes: dict[str, int] = {}
    if spec_path.is_file():
        spec = parse_conf(spec_path)
        for name, stanza in spec.stanzas.items():
            if name == "default":
                continue
            if "://" not in name:
                lint.add("EXT040", "error", spec_path, stanza.line,
                         f"[{name}] in inputs.conf.spec must be written [{name}://<name>]; a bare stanza is skipped and the input type never registers")
                continue
            scheme, _, rest = name.partition("://")
            if rest != "<name>":
                lint.add("EXT040", "error", spec_path, stanza.line,
                         f"[{name}]: the part after :// must be the literal placeholder <name>")
            if not stanza.options:
                lint.add("EXT040", "error", spec_path, stanza.line, f"[{name}] declares no parameters; Splunk skips empty spec stanzas")
            schemes[scheme] = stanza.line
            if not any(lint.script_exists(scheme + ext) for ext in (".py", ".sh", ".exe", ".bat", ".cmd", "")):
                lint.add("EXT041", "error", spec_path, stanza.line, f"modular input '{scheme}' has no bin/{scheme}.py script")
            if lint.app_id and not scheme.lower().startswith(re.sub(r"[^a-z0-9]", "_", lint.app_id.lower())[:4]):
                lint.add("EXT042", "info", spec_path, stanza.line,
                         f"modular input scheme '{scheme}' is not prefixed with the app id; scheme names are global and the first app wins")
    inputs = lint.conf("inputs")
    if inputs:
        for name, stanza in inputs.stanzas.items():
            scheme = name.split("://", 1)[0] if "://" in name else name
            if name == "default":
                lint.add("CONF002", "error", inputs.path, stanza.line, "[default] in inputs.conf changes defaults for every input on the instance")
                continue
            if name.startswith(CLOUD_DENIED_INPUTS) or name in {"http", "SSL"}:
                lint.add("EXT043", "error", inputs.path, stanza.line, f"[{name}] network/system inputs are prohibited in apps for Splunk Cloud",
                         cloud_only=True)
            if name.startswith(WINDOWS_INPUTS):
                lint.add("EXT043", "error", inputs.path, stanza.line, f"[{name}] Windows-only input: prohibited on Splunk Cloud", cloud_only=True)
            if name.startswith("http://") and stanza.get("token"):
                lint.add("EXT044", "error", inputs.path, stanza.line_of("token"),
                         "a HEC token must not ship in an app; the administrator creates it (ACS on Splunk Cloud)")
            if name.startswith("batch://") and stanza.get("move_policy") != "sinkhole":
                lint.add("EXT043", "error", inputs.path, stanza.line, f"[{name}] batch inputs must set move_policy = sinkhole", cloud_only=True)
            if name.startswith("script://"):
                command = name[len("script://"):]
                script = command.replace("\\", "/").rsplit("/", 1)[-1].split()[0] if command else ""
                if command.endswith(".path"):
                    lint.add("EXT045", "error", inputs.path, stanza.line, "scripted input through a .path pointer file is prohibited", cloud_only=True)
                elif script and not lint.script_exists(script):
                    lint.add("EXT045", "error", inputs.path, stanza.line, f"scripted input script bin/{script} does not exist")
                if script.endswith(".py"):
                    python_required(lint, inputs, stanza, "scripted input")
                if stanza.get("passAuth"):
                    lint.add("SEC017", "warn", inputs.path, stanza.line_of("passAuth"),
                             f"passAuth = {stanza.get('passAuth')}: the script receives a session key for that user on stdin; "
                             "use the least-privileged account that works")
                interval = stanza.get("interval")
                if interval and re.match(r"^\d+(\.\d+)?$", interval) and float(interval) < 10:
                    lint.add("EXT046", "warn", inputs.path, stanza.line_of("interval"), f"interval = {interval}s spawns a process very often")
            if scheme in schemes:
                has_instances = any(n.startswith(scheme + "://") for n in inputs.stanzas)
                scheme_stanza = inputs.stanzas.get(scheme)
                if "://" in name:
                    if not (scheme_stanza and "python.required" in scheme_stanza.options):
                        python_required(lint, inputs, stanza, "modular input")
                    if not truthy(stanza.get("disabled")) and stanza.get("disabled", "") == "":
                        lint.add("EXT047", "warn", inputs.path, stanza.line,
                                 f"[{name}] ships enabled; inputs that need credentials or tenant-specific settings should ship with disabled = 1")
                elif not has_instances:
                    python_required(lint, inputs, stanza, "modular input")
            elif "://" not in name and name not in {"http", "SSL", "splunktcp"} and not schemes:
                pass
        for scheme, line in schemes.items():
            names = [n for n in inputs.stanzas if n == scheme or n.startswith(scheme + "://")]
            if not names:
                lint.add("EXT048", "warn", inputs.path, 0,
                         f"modular input '{scheme}' has no stanza in default/inputs.conf; add [{scheme}] with python.required/python.version")
    elif schemes:
        lint.add("EXT048", "warn", spec_path, 0,
                 "modular input(s) declared but default/inputs.conf is missing; add a scheme stanza with python.required/python.version")
    # ---- transforms.conf external lookups
    transforms = lint.conf("transforms")
    if transforms:
        referenced = set()
        for name, stanza in transforms.stanzas.items():
            filename = stanza.get("filename")
            if filename:
                referenced.add(filename)
                if not (app / "lookups" / filename).is_file() and not filename.startswith("$"):
                    lint.add("EXT050", "warn", transforms.path, stanza.line_of("filename"),
                             f"[{name}] lookup file lookups/{filename} is not in the app")
            command = stanza.get("external_cmd")
            if command:
                script = command.split()[0]
                if not lint.script_exists(script):
                    lint.add("EXT051", "error", transforms.path, stanza.line_of("external_cmd"),
                             f"[{name}] external_cmd script bin/{script} does not exist")
                if script.endswith(".py"):
                    python_required(lint, transforms, stanza, "external lookup", require_legacy=False)
            if stanza.get("external_type") == "kvstore":
                collection = stanza.get("collection")
                colls = lint.conf("collections")
                if collection and (not colls or collection not in colls.stanzas):
                    lint.add("EXT052", "warn", transforms.path, stanza.line_of("collection"),
                             f"[{name}] refers to KV Store collection '{collection}' that default/collections.conf does not define")
        lookups = app / "lookups"
        if lookups.is_dir():
            for item in sorted(lookups.glob("*.csv")):
                if item.name not in referenced:
                    lint.add("EXT053", "info", item, 0, "lookup file has no lookup definition in transforms.conf")
                check_csv(lint, item)
    # ---- savedsearches / macros
    saved = lint.conf("savedsearches")
    if saved:
        own_commands = set(lint.conf("commands").stanzas) if lint.conf("commands") else set()
        live: list[tuple[str, int, bool]] = []  # scheduled searches that run from the moment the app is installed
        for name, stanza in saved.stanzas.items():
            if name == "default":
                continue
            search = stanza.get("search")
            scheduled = truthy(stanza.get("enableSched")) or bool(stanza.get("cron_schedule"))
            if truthy(stanza.get("enableSched")) and not truthy(stanza.get("disabled")):
                acts = bool(re.search(r"\|\s*(outputlookup|outputcsv|collect|mcollect|sendalert|sendemail|map)\b", search)) or \
                    any(re.search(r"\|\s*" + re.escape(command) + r"\b", search) for command in own_commands)
                live.append((name, stanza.line, acts))
            earliest, latest = stanza.get("dispatch.earliest_time"), stanza.get("dispatch.latest_time")
            # A search that starts with a generating command (| inputlookup, | rest, | tstats ...) reads no events by
            # time range; AppInspect exempts it from both time-bound checks, and so does this rule.
            generating = search.strip().startswith("|")
            if scheduled:
                if not generating and not (earliest or stanza.get("dispatch.index_earliest")
                                           or re.search(r"\b(_index_)?earliest\s*=", search)):
                    lint.add("EXT060", "error", saved.path, stanza.line,
                             f"scheduled search '{name}' has no dispatch.earliest_time: it would scan all time on every run")
                if not generating and not (latest or stanza.get("dispatch.index_latest")):
                    lint.add("EXT060", "error", saved.path, stanza.line, f"scheduled search '{name}' has no dispatch.latest_time")
                cron = stanza.get("cron_schedule")
                if cron:
                    fields = cron.split()
                    if len(fields) != 5:
                        lint.add("EXT061", "error", saved.path, stanza.line_of("cron_schedule"), f"cron_schedule {cron!r} needs exactly five fields")
                    else:
                        runs = cron_runs_per_hour(fields[0])
                        if runs > 12:
                            lint.add("EXT061", "error", saved.path, stanza.line_of("cron_schedule"),
                                     f"'{name}' runs about {runs} times an hour; apps may schedule at most every 5 minutes", cloud_only=True)
                if not stanza.get("disabled") and stanza.get("action.email") == "1":
                    lint.add("EXT062", "info", saved.path, stanza.line, f"alert '{name}' ships enabled with an email action")
            if re.match(r"^rt", earliest) or re.match(r"^rt", latest):
                lint.add("EXT063", "error", saved.path, stanza.line_of("dispatch.earliest_time"),
                         f"'{name}' is a real-time search; ship scheduled searches instead", cloud_only=True)
            for key in ("action.script", "action.script.filename"):
                if stanza.get(key) not in {"", "0"}:
                    lint.add("EXT064", "error", saved.path, stanza.line_of(key), f"'{name}' uses the removed run-a-script alert action; write a custom alert action")
            if stanza.get("action.populate_lookup") not in {"", "0"}:
                lint.add("EXT064", "error", saved.path, stanza.line_of("action.populate_lookup"),
                         f"'{name}' uses action.populate_lookup; use '| outputlookup' in the search instead")
            check_spl(lint, saved.path, stanza.line_of("search"), name, search)
        if live:
            acting = [name for name, _, acts in live if acts]
            lint.add("EXT062", "warn" if acting else "info", saved.path, live[0][1],
                     f"{len(live)} scheduled search(es) ship enabled ({', '.join(n for n, _, _ in live[:6])}{' ...' if len(live) > 6 else ''}): "
                     "they run from the moment the app is installed, on every search head, before anyone has configured it"
                     + (f"; {len(acting)} of them write data, send something or call the app's own commands" if acting else ""),
                     "ship them with disabled = 1 and let the setup page or the administrator enable them")
    macros = lint.conf("macros")
    if macros:
        for name, stanza in macros.stanzas.items():
            check_spl(lint, macros.path, stanza.line_of("definition"), f"macro {name}", stanza.get("definition"))
            if truthy(stanza.get("iseval")):
                lint.add("SEC016", "info", macros.path, stanza.line_of("iseval"),
                         f"macro '{name}' is an eval-based macro: its arguments are evaluated, review for injection")


def cron_runs_per_hour(minute_field: str) -> int:
    runs = 0
    for part in minute_field.split(","):
        step = 1
        if "/" in part:
            part, _, raw_step = part.partition("/")
            step = int(raw_step) if raw_step.isdigit() and int(raw_step) > 0 else 1
        if part in {"*", ""}:
            runs += len(range(0, 60, step))
        elif "-" in part:
            low, _, high = part.partition("-")
            if low.isdigit() and high.isdigit():
                runs += len(range(int(low), int(high) + 1, step))
        else:
            runs += 1
    return runs


def check_spl(lint: Lint, path: Path, line: int, label: str, spl: str) -> None:
    if not spl:
        return
    if re.search(r"\bindex\s*=\s*\*(?![\w*])", spl):
        lint.add("EXT065", "error", path, line, f"{label}: 'index=*' searches every index; name the index or use an index macro the admin sets",
                 cloud_only=True)
    for command in RISKY_SPL:
        if re.search(r"\|\s*" + command + r"\b", spl):
            severity = "error" if command in {"runshellscript", "tscollect", "script", "run"} else "info"
            lint.add("SEC016", severity, path, line,
                     f"{label} uses '| {command}', a command that writes data, runs code or sends data out; "
                     "it triggers the risky-command safeguard and needs a deliberate reason")
    if re.search(r"\|\s*(join|transaction|append|appendcols)\b", spl):
        lint.add("EXT066", "info", path, line, f"{label} uses join/transaction/append: check whether stats can do the same job more cheaply")
    if re.match(r"\s*(search\s+)?\*\s*(\||$)", spl) or re.search(r"\ball\s*time\b", spl, re.I):
        lint.add("EXT066", "warn", path, line, f"{label} is not scoped by index/sourcetype")
    # sort keeps 10,000 results unless it is given a count; 0 means all
    unbounded = re.search(r"\|\s*sort\b(?!\s+(?:limit\s*=\s*)?\d)", spl)
    if unbounded:
        writer = re.search(r"\|\s*(outputlookup|outputcsv|collect|mcollect|sendalert)\b", spl[unbounded.end():])
        if writer:
            lint.add("EXT082", "warn", path, line,
                     f"{label}: 'sort' without a count keeps 10,000 results, and '{writer.group(1)}' then writes only those",
                     "write 'sort 0 <fields>' when every row must survive")
        else:  # one lead per file, however many searches it has
            rel = path.relative_to(lint.app).as_posix()
            earlier = next((f for f in lint.findings if f["rule"] == "EXT082" and f["severity"] == "info" and f["file"] == rel), None)
            if earlier is None:
                lint.add("EXT082", "info", path, line,
                         f"{label}: 'sort' without a count keeps 10,000 results; use 'sort 0 <fields>' where the full list matters")
            else:
                count = int(re.search(r"\((\d+) searches in this file\)$", earlier["message"]).group(1)) + 1 \
                    if earlier["message"].endswith("in this file)") else 2
                earlier["message"] = re.sub(r" \(\d+ searches in this file\)$", "", earlier["message"]) + f" ({count} searches in this file)"


def check_csv(lint: Lint, path: Path) -> None:
    try:
        raw = path.read_bytes()
    except OSError:
        return
    if not raw.strip():
        lint.add("EXT054", "warn", path, 0, "lookup file is empty")
        return
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        lint.add("EXT054", "warn", path, 0, "lookup file is not valid UTF-8")
        return
    if "\r" in text and "\n" not in text:
        lint.add("EXT054", "warn", path, 0, "lookup file uses classic Mac (CR-only) line endings")
    header = text.splitlines()[0]
    if len(header) > 4096:
        lint.add("EXT054", "warn", path, 1, "lookup header is longer than 4096 characters")
    if header.count(",") == 0:
        lint.add("EXT054", "warn", path, 1, "lookup file has a single column; a lookup needs at least two")
    if len(raw) > 50 * 1024 * 1024:
        lint.add("EXT054", "warn", path, 0, "lookup larger than 50 MB bloats the knowledge bundle replicated to indexers; use a KV Store collection")


# --------------------------------------------------------------------------- dashboards / UI

TOKEN_RE = re.compile(r"\$([A-Za-z_][\w.:\-]*)(\|[a-z])?\$")


# Views that the Search app exports to every app; a navigation may link to them without shipping them.
SHARED_VIEWS = {"search", "datasets", "reports", "alerts", "dashboards", "analytics_workspace", "dataset", "report", "alert"}


def check_nav(lint: Lint) -> None:
    """A menu entry for a view the app does not ship stays empty unless another app happens to export that view."""
    nav = lint.app / "default" / "data" / "ui" / "nav" / "default.xml"
    views_dir = lint.app / "default" / "data" / "ui" / "views"
    if not nav.is_file():
        return
    try:
        root = ET.parse(nav).getroot()
    except ET.ParseError:
        return  # reported by the XML check
    shipped = {p.stem for p in views_dir.glob("*.xml")} if views_dir.is_dir() else set()
    text = lint.read(nav)
    for element in root.iter("view"):
        name = element.get("name")
        if name and name not in shipped and name not in SHARED_VIEWS:
            lint.add("UI013", "warn", nav, line_of(text, f'name="{name}"'),
                     f"navigation links to view '{name}', which this app does not ship: the entry shows only where another app exports "
                     "a view of that name")


def check_ui(lint: Lint) -> None:
    app = lint.app
    static_dir = app / "appserver" / "static"
    check_nav(lint)
    for path in sorted(app.rglob("*.xml")):
        if lint.is_vendored(path):
            continue
        try:
            tree = ET.parse(path)
        except ET.ParseError as exc:
            lint.add("UI001", "error", path, getattr(exc, "position", (0, 0))[0], f"XML is not well-formed: {exc}")
            continue
        root = tree.getroot()
        if root.tag not in {"dashboard", "form"}:
            continue
        version = root.get("version")
        text = lint.read(path)
        if version is None:
            lint.add("UI002", "error", path, 1,
                     f"<{root.tag}> has no version attribute; Simple XML must declare version=\"1.1\" (jQuery 3.5 runtime)",
                     f'<{root.tag} version="1.1">')
        elif version == "2":
            definition = root.find("definition")
            if definition is None or not (definition.text or "").strip():
                lint.add("UI003", "error", path, 1, "Dashboard Studio view has no <definition> JSON")
            else:
                try:
                    check_studio(lint, path, json.loads(definition.text))
                except ValueError as exc:
                    lint.add("UI003", "error", path, 1, f"Dashboard Studio <definition> is not valid JSON: {exc}")
            continue
        elif version not in {"1.1"}:
            lint.add("UI002", "error", path, 1, f'version="{version}": use version="1.1" for Simple XML or "2" for Dashboard Studio')
        for attr in ("script", "stylesheet"):
            for ref in [r.strip() for r in (root.get(attr) or "").split(",") if r.strip()]:
                name = ref.split(":", 1)[1] if ":" in ref else ref
                if "://" in ref:
                    lint.add("SEC011", "error", path, 1, f"{attr}=\"{ref}\" loads code from another origin; bundle it in appserver/static")
                elif ":" not in ref and not (static_dir / name.lstrip("/")).is_file():
                    lint.add("UI004", "error", path, 1, f"{attr}=\"{ref}\" but appserver/static/{name} does not exist (names are case-sensitive)")
        if re.search(r"<iframe\b", text, re.I):
            lint.add("UI005", "error", path, line_of(text, "<iframe"), "inline frames are not allowed in dashboards for Splunk Cloud", cloud_only=True)
        # markup inside an <html> panel is plain HTML: its ids follow HTML rules, not Simple XML's
        inside_html = {child for html in root.iter("html") for child in html.iter() if child is not html}
        for element in root.iter():
            if element in inside_html:
                continue
            ident = element.get("id")
            if ident and not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", ident) and element.tag in {"panel", "row", "table", "chart",
                                                                                                "single", "html", "input", "search"}:
                lint.add("UI006", "error", path, line_of(text, f'id="{ident}"'),
                         f'id="{ident}": Simple XML ids must be letters, digits and underscores')
        text_inputs = {i.get("token") for i in root.iter("input") if i.get("type") in {"text", None} and i.get("token")}
        all_inputs = {i.get("token") for i in root.iter("input") if i.get("token")}
        cursor: dict[str, int] = {}
        spliced: set = set()  # tokens of dropdowns, radios, multiselects and time pickers used in SPL without a filter

        def next_line(needle: str) -> int:
            """Line of the next occurrence not yet reported, so the same token in four panels gives four lines."""
            start = text.find(needle, cursor.get(needle, 0))
            if start < 0:
                start = text.find(needle)
            if start < 0:
                return 0
            cursor[needle] = start + len(needle)
            return text.count("\n", 0, start) + 1

        for query in root.iter("query"):
            spl = query.text or ""
            for match in TOKEN_RE.finditer(spl):
                token, filt = match.group(1), match.group(2)
                base = token[len("form."):] if token.startswith("form.") else token
                if filt == "|n":
                    lint.add("SEC012", "warn", path, next_line(match.group(0)),
                             f"${token}|n$ disables escaping inside a search string")
                elif filt is None and base in text_inputs:
                    quoted = spl[max(0, match.start() - 1):match.start()] == '"' and spl[match.end():match.end() + 1] == '"'
                    fix = (f"remove the quotes around the token and write ${token}|s$: the filter adds the quotes and escapes the value"
                           if quoted else
                           f"use ${token}|s$ so the value is quoted and escaped, and never place it where a command name is expected")
                    lint.add("SEC012", "warn", path, next_line(match.group(0)),
                             f"free-text input token ${token}$ is spliced into SPL as-is: a user (or a crafted link) can inject search commands",
                             fix)
                elif filt is None and base in all_inputs and re.search(r"\|\s*\$" + re.escape(token) + r"\$", spl):
                    lint.add("SEC012", "warn", path, next_line(match.group(0)),
                             f"token ${token}$ is used where a command or pipeline is expected; its value can also be set through the URL")
                elif filt is None and base in all_inputs:
                    spliced.add(token)
            check_spl(lint, path, line_of(text, spl.strip()[:40]) if spl.strip() else 0, f"dashboard search in {path.name}", spl)
            if re.search(r"<earliest>\s*rt|<latest>\s*rt", text):
                lint.add("UI007", "warn", path, 0, "real-time dashboard search: expensive, one core per open browser tab")
        if spliced:
            names = sorted(spliced)
            lint.add("SEC012", "info", path, line_of(text, f"${names[0]}$"),
                     f"{len(names)} choice-input token(s) go into SPL without a filter ({', '.join('$' + n + '$' for n in names[:8])}"
                     f"{' ...' if len(names) > 8 else ''}): the list in the form does not limit the value, a link can set form.<token> to anything",
                     "use $token|s$ for values, or map the choice to fixed SPL in a <change> handler")
        for html in root.iter("html"):
            inner = ET.tostring(html, encoding="unicode")
            for match in TOKEN_RE.finditer(inner):
                if match.group(2) == "|n":
                    lint.add("SEC012", "warn", path, line_of(text, match.group(0)),
                             f"${match.group(1)}|n$ inside an <html> panel prints the token unescaped: stored/reflected XSS if the value can contain markup")
            if re.search(r"<script\b|\bon\w+\s*=|javascript:", inner, re.I):
                lint.add("SEC012", "warn", path, line_of(text, "<html"), "<html> panel contains script, an inline event handler or a javascript: URL")
        for link in list(root.iter("link")) + list(root.iter("set")) + list(root.iter("eval")):
            value = link.text or ""
            if link.tag == "link" and "|n$" in value:
                lint.add("SEC012", "warn", path, line_of(text, value.strip()[:30]), "drilldown link uses |n: the token is not URL-encoded")
            if link.tag == "link" and re.match(r"\s*\$[^$]+\$\s*$", value):
                lint.add("SEC012", "warn", path, line_of(text, value.strip()[:30]),
                         "drilldown link is built entirely from a token: open redirect / javascript: URL if the value is attacker-controlled")
    html_dir = app / "default" / "data" / "ui" / "html"
    if html_dir.is_dir() and any(html_dir.iterdir()):
        lint.add("UI008", "error", html_dir, 0, "HTML dashboards are removed; rebuild them as Simple XML, Dashboard Studio or a React page")
    for path in sorted(app.rglob("*.json")):
        if lint.is_vendored(path) or path.stat().st_size > 5_000_000:
            continue
        try:
            json.loads(path.read_text(encoding="utf-8-sig", errors="replace"))
        except ValueError as exc:
            lint.add("UI009", "error", path, getattr(exc, "lineno", 0), f"JSON is not well-formed: {exc}")
    templates = [p for p in (app / "appserver").rglob("*") if p.is_file() and p.parent.name in {"templates", "modules"}] \
        if (app / "appserver").is_dir() else []
    for path in templates:
        if path.suffix in {".html", ".mako"} and re.search(r"<%|\$\{", lint.read(path)):
            lint.add("UI010", "error", path, 0, "custom Mako template with code: executes Python inside Splunk Web and is being rejected by AppInspect")
    if (app / "appserver" / "controllers").is_dir():
        lint.add("UI010", "warn", app / "appserver" / "controllers", 0, "custom CherryPy controllers are deprecated; use a REST handler exposed through web.conf")


def check_studio(lint: Lint, path: Path, definition) -> None:
    """Structural traps in a Dashboard Studio definition (reported by Splunk's dashboard converter skill)."""
    if not isinstance(definition, dict):
        return
    raw = json.dumps(definition)
    expressions = definition.get("expressions") or {}
    conditions = expressions.get("conditions") if isinstance(expressions.get("conditions"), dict) else {}
    known = set(expressions) | set(conditions)
    for kind, name in sorted(set(re.findall(r"\$(eval|condition):([A-Za-z0-9_.\-]+)\$", raw))):
        if name not in known:
            lint.add("UI012", "warn", path, 1, f"${kind}:{name}$ does not resolve to an entry under 'expressions'")

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key in {"showConditions", "hideConditions"} and isinstance(value, list):
                    for ref in value:
                        if isinstance(ref, str) and conditions and ref not in conditions:
                            lint.add("UI012", "warn", path, 1,
                                     f"{key} refers to '{ref}', which is not a key under expressions.conditions "
                                     "(the list takes the key, not the condition's name)")
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(definition)
    for name, expression in list(conditions.items()) + [(k, v) for k, v in expressions.items() if k != "conditions"]:
        value = expression.get("value") if isinstance(expression, dict) else expression
        if isinstance(value, str):
            if re.search(r"(?<![=!<>])==(?!=)", value):
                lint.add("UI012", "warn", path, 1, f"expression '{name}' uses '==': Studio expressions are JSONata, where equality is '='")
            if re.search(r"\$isSet\(\s*[\"']", value):
                lint.add("UI012", "warn", path, 1,
                         f"expression '{name}': write $isSet($token$), not $isSet(\"token\"), or it is not re-evaluated when the token changes")
    for name, item in (definition.get("inputs") or {}).items():
        options = item.get("options") if isinstance(item, dict) else None
        if isinstance(options, dict):
            for entry in options.get("items") or []:
                if isinstance(entry, dict) and entry.get("value") == "":
                    lint.add("UI012", "warn", path, 1,
                             f"input '{name}' has an item with an empty value: Studio drops it silently; use a sentinel such as \"none\"")
    for key, source in (definition.get("dataSources") or {}).items():
        for label in (key, source.get("name") if isinstance(source, dict) else None):
            if isinstance(label, str) and not re.fullmatch(r"[A-Za-z0-9 _.\-]+", label):
                lint.add("UI012", "warn", path, 1, f"data source name '{label}' may contain only letters, digits, spaces, '-', '_' and '.'")
        query = (source.get("options") or {}).get("query") if isinstance(source, dict) else None
        if isinstance(query, str):
            check_spl(lint, path, 1, f"data source {key}", query)
    check_studio_references(lint, path, definition)


def check_studio_references(lint: Lint, path: Path, definition: dict) -> None:
    """Dangling references inside a Studio definition: the editor accepts them and shows an empty panel."""
    def section(name: str) -> dict:
        value = definition.get(name)
        return value if isinstance(value, dict) else {}

    sources, visualizations, inputs, layout = section("dataSources"), section("visualizations"), section("inputs"), section("layout")
    for kind, items in (("visualization", visualizations), ("input", inputs)):
        for name, item in items.items():
            refs = item.get("dataSources") if isinstance(item, dict) else None
            for role, ref in (refs.items() if isinstance(refs, dict) else []):
                if isinstance(ref, str) and ref not in sources:
                    lint.add("UI012", "warn", path, 1, f"{kind} '{name}' uses data source '{ref}' ({role}), which is not defined")
    for key, source in sources.items():
        if not isinstance(source, dict):
            continue
        options = source.get("options") if isinstance(source.get("options"), dict) else {}
        if source.get("type") == "ds.savedSearch" and not options.get("ref"):
            lint.add("UI012", "warn", path, 1, f"data source '{key}' is a ds.savedSearch without options.ref (the name of the report)")
        if source.get("type") == "ds.chain":
            seen, current = {key}, options.get("extend")
            if not isinstance(current, str) or current not in sources:
                lint.add("UI012", "warn", path, 1, f"chain data source '{key}' extends '{current}', which is not defined")
                continue
            while isinstance(current, str) and current in sources:
                if current in seen:
                    lint.add("UI012", "warn", path, 1, f"chain data source '{key}' extends itself through '{current}'")
                    break
                seen.add(current)
                parent = sources[current] if isinstance(sources[current], dict) else {}
                current = (parent.get("options") or {}).get("extend") if parent.get("type") == "ds.chain" else None
    for ref in layout.get("globalInputs") or []:
        if isinstance(ref, str) and ref not in inputs:
            lint.add("UI012", "warn", path, 1, f"layout.globalInputs lists '{ref}', which is not defined under inputs")
    definitions = layout.get("layoutDefinitions") if isinstance(layout.get("layoutDefinitions"), dict) else {}
    tabs = layout.get("tabs") if isinstance(layout.get("tabs"), dict) else {}
    for tab in tabs.get("items") or []:
        if isinstance(tab, dict) and isinstance(tab.get("layoutId"), str) and tab["layoutId"] not in definitions:
            lint.add("UI012", "warn", path, 1, f"tab '{tab.get('label', '')}' points to layout '{tab['layoutId']}', which is not defined")
    for holder in [layout] + [d for d in definitions.values() if isinstance(d, dict)]:
        for entry in holder.get("structure") or []:
            ref = entry.get("item") if isinstance(entry, dict) else None
            if isinstance(ref, str) and ref not in visualizations and ref not in inputs:
                lint.add("UI012", "warn", path, 1, f"the layout places '{ref}', which is neither a visualization nor an input")


def line_of(text: str, needle: str) -> int:
    if not needle:
        return 0
    index = text.find(needle)
    return text.count("\n", 0, index) + 1 if index != -1 else 0


# --------------------------------------------------------------------------- security

def check_security(lint: Lint) -> None:
    app = lint.app
    inventory: list[str] = []
    for path in sorted(lint.files()):
        rel = path.relative_to(app)
        suffix = path.suffix.lower()
        if path.name == "METADATA" and path.parent.name.endswith(".dist-info"):
            meta = lint.read(path, 200_000)
            name = re.search(r"^Name:\s*(.+)$", meta, re.M)
            version = re.search(r"^Version:\s*(.+)$", meta, re.M)
            if name and version:
                inventory.append(f"{name.group(1).strip()}=={version.group(1).strip()}")
                if name.group(1).strip().lower() in {"splunk-sdk", "splunk_sdk"}:
                    parts = [int(p) for p in re.findall(r"\d+", version.group(1))[:3]] + [0, 0, 0]
                    if tuple(parts[:3]) < (2, 0, 2):
                        lint.add("SEC019", "error", path, 0, f"bundled splunk-sdk {version.group(1).strip()} is below the minimum AppInspect accepts (2.0.2)")
            continue
        if path.name == "__init__.py" and path.parent.name == "splunklib":
            # an SDK copied in without its dist-info still has to be found: AppInspect reads this file too
            found = re.search(r"__version_info__\s*=\s*\(([^)]*)\)", lint.read(path, 200_000))
            if found:
                numbers = [int(n) for n in re.findall(r"\d+", found.group(1))[:3]] + [0, 0, 0]
                if not any(item.lower().startswith(("splunk-sdk==", "splunk_sdk==")) for item in inventory):
                    inventory.append(f"splunk-sdk=={'.'.join(map(str, numbers[:3]))} (in {rel.parent.as_posix()}, no dist-info)")
                if tuple(numbers[:3]) < (2, 0, 2):
                    lint.add("SEC019", "error", path, 0,
                             f"bundled splunk-sdk {'.'.join(map(str, numbers[:3]))} is below the minimum AppInspect accepts (2.0.2)")
        if suffix not in TEXT_SUFFIXES or lint.is_vendored(path):
            continue
        text = lint.read(path)
        if not text:
            continue
        scan_secrets(lint, path, text)
        if suffix == ".py":
            scan_python(lint, path, text)
        elif suffix in {".js", ".jsx", ".ts", ".tsx"} and not path.name.endswith(".min.js"):
            scan_js(lint, path, text)
        elif suffix in {".sh", ".bash", ".bat", ".cmd", ".ps1"} or (rel.parts[0] == "bin" and suffix == ""):
            scan_shell(lint, path, text)
        if "169.254.169.254" in text:
            lint.add("SEC010", "error", path, line_of(text, "169.254.169.254"), "talks to the cloud instance metadata endpoint", cloud_only=True)
    check_imports(lint)
    if inventory:
        lint.add("SEC019", "info", "", 0,
                 "bundled Python packages (check each against known CVEs, e.g. with pip-audit or osv.dev): " + ", ".join(sorted(set(inventory))))
    commands = lint.conf("commands")
    if commands:
        for name, stanza in commands.stanzas.items():
            if name != "default" and "is_risky" not in stanza.options:
                lint.add("SEC015", "info", commands.path, stanza.line,
                         f"search command '{name}': if it writes data, calls external systems or runs code, set is_risky = true so "
                         "Splunk warns before it runs from a link or dashboard")


def scan_secrets(lint: Lint, path: Path, text: str) -> None:
    suffix = path.suffix.lower()
    for regex, label in TOKEN_SHAPES:
        match = regex.search(text)
        if match:
            lint.add("SEC001", "error", path, text.count("\n", 0, match.start()) + 1, f"looks like a hard-coded {label}",
                     "store secrets with storage/passwords at setup time; never ship them")
    if suffix in {".conf", ".meta", ".cfg", ".ini"}:
        for number, raw in enumerate(text.splitlines(), 1):
            if raw.lstrip().startswith("#") or "=" not in raw:
                continue
            key, _, value = raw.partition("=")
            key, value = key.strip(), value.strip().strip("\"'")
            if "default" in path.parts and value.lower() in {"0", "false", "no", "off"} and re.fullmatch(
                    r"(?i)(ssl_?verify|verify_?ssl|(ssl_?)?cert(ificate)?_?verify|verify_?(ssl_?)?cert(ificate)?s?|verify)", key):
                lint.add("SEC002", "error", path, number,
                         f"'{key} = {value}' ships TLS certificate verification switched off: every install starts insecure",
                         "ship it on; let an administrator turn it off knowingly, or better, let them supply a CA bundle")
            if key.startswith(("python.", "param._", "label", "description", "search", "definition", "args", "capability",
                               "access", "passSystemAuth", "passAuth", "passSession", "passConf", "token_", "link.",
                               "reload.", "conf_replication_include.", "field.", "accelerated_fields.")) or \
                    key in {"token", "tokens", "is_token", "password_field"} and path.name != "inputs.conf":
                continue                                    # settings whose name mentions a secret but holds none
            if SECRET_KEY_RE.search(key) and not PLACEHOLDER_RE.match(value) and len(value) >= 6 and " " not in value:
                lint.add("SEC001", "error", path, number, f"'{key}' holds what looks like a clear-text secret",
                         "leave it empty in default/ and collect it on a setup page that writes to storage/passwords")
    elif suffix in {".py", ".js", ".ts", ".sh", ".json", ".xml", ".yml", ".yaml"}:
        pattern = re.compile(r"""(?ix)\b([A-Za-z_][\w\-]*?(?:password|passwd|secret|api_?key|apikey|token|client_secret|private_key|auth_key))
                                 ["']?\s*[:=]\s*["']([^"'\s]{8,})["']""")
        for match in pattern.finditer(text):
            value = match.group(2)
            if PLACEHOLDER_RE.match(value) or re.search(r"[{}$<>%]|\.get\(|os\.environ", value) or value.lower() in {
                    "password", "clear_password", "session_key", "sessionkey", "api_key", "secret", "token", "username"}:
                continue
            if re.search(r"[A-Za-z]", value) and re.search(r"\d", value):
                lint.add("SEC001", "warn", path, text.count("\n", 0, match.start()) + 1,
                         f"'{match.group(1)}' is assigned a literal that looks like a secret", "read it from storage/passwords at runtime")


def call_name(node: ast.Call) -> str:
    func = node.func
    parts = []
    while isinstance(func, ast.Attribute):
        parts.append(func.attr)
        func = func.value
    if isinstance(func, ast.Name):
        parts.append(func.id)
    return ".".join(reversed(parts))


SECRET_NAME_RE = re.compile(r"(?i)(session_?key|password|passwd|secret|api_?key|token|clear_password|authorization|authtoken)$")


def logged_secret(node: ast.Call) -> str:
    """Name of a secret-looking value that reaches a log call (bool(x), len(x), x is None do not count)."""
    def walk(expr) -> str:
        if isinstance(expr, ast.Compare):
            return ""
        if isinstance(expr, ast.Call) and call_name(expr) in {"bool", "len", "type", "isinstance", "mask", "redact"}:
            return ""
        if isinstance(expr, ast.Name) and SECRET_NAME_RE.search(expr.id):
            return expr.id
        if isinstance(expr, ast.Attribute) and SECRET_NAME_RE.search(expr.attr):
            return expr.attr
        if isinstance(expr, ast.Subscript):
            key = expr.slice
            if isinstance(key, ast.Constant) and isinstance(key.value, str) and SECRET_NAME_RE.search(key.value):
                return key.value
        for child in ast.iter_child_nodes(expr):
            found = walk(child)
            if found:
                return found
        return ""

    for arg in list(node.args) + [keyword.value for keyword in node.keywords]:
        found = walk(arg)
        if found:
            return found
    return ""


def binary_kind(path: Path) -> str:
    """'macos', 'windows', 'linux' or '' from the file's magic number (never executes anything)."""
    try:
        with open(path, "rb") as handle:
            magic = handle.read(4)
    except OSError:
        return ""
    if magic in (b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xfe\xed\xfa\xcf", b"\xfe\xed\xfa\xce"):
        return "macos"
    if magic == b"\xca\xfe\xba\xbe" and path.suffix.lower() != ".class":    # fat Mach-O; Java classes share it
        return "macos"
    if magic == b"\x7fELF":
        return "linux"
    if magic[:2] == b"MZ" and path.suffix.lower() in {".pyd", ".exe", ".dll", ".sys", ""}:
        return "windows"
    return ""


def expose_regex(pattern: str) -> "re.Pattern[str]":
    """web.conf [expose:*] pattern -> regex: '*' is one path element, '**' any number of them."""
    parts = []
    for piece in re.split(r"(\*\*|\*)", pattern.strip().strip("/")):
        if piece == "**":
            parts.append(".*")
        elif piece == "*":
            parts.append("[^/]+")
        else:
            parts.append(re.escape(piece))
    return re.compile("^" + "".join(parts) + "(/.*)?$")


# Not shipped with Splunk's Python: an app that imports them must vendor them.
NEVER_BUNDLED = {"splunklib", "solnlib", "splunktaucclib"}


def check_imports(lint: Lint) -> None:
    """Imports that will raise ImportError inside Splunk because the package is not in the app."""
    # sys.stdlib_module_names exists from Python 3.10. Without it only the packages that are
    # known never to ship with Splunk can be judged; the general check is skipped.
    stdlib = getattr(sys, "stdlib_module_names", None)
    if stdlib is None:
        print("note: on Python older than 3.10 the unvendored-import check (EXT075) covers only "
              + ", ".join(sorted(NEVER_BUNDLED)) + "; run the linter with Python 3.10+ for the full check",
              file=sys.stderr)
    available = {"splunk"}                                  # Splunk's own internal package
    search_dirs = lint.bin_dirs() + [d / "lib" for d in lint.bin_dirs()] + [lint.app / "lib"]
    for directory in search_dirs:
        if directory.is_dir():
            for entry in directory.iterdir():
                available.add(entry.stem if entry.is_file() else entry.name)
            # vendored code is not always in bin/lib: bin/vendor, bin/packages, bin/<app>/aob_py3 are common too
            for init in directory.rglob("__init__.py"):
                available.add(init.parent.name)
            for module in directory.rglob("*.py"):
                available.add(module.stem)
    missing: dict[str, tuple[Path, int]] = {}
    for directory in lint.bin_dirs():
        for path in sorted(directory.rglob("*.py")):
            if lint.is_vendored(path):
                continue
            try:
                tree = ast.parse(lint.read(path))
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                roots: list[str] = []
                if isinstance(node, ast.Import):
                    roots = [alias.name.split(".")[0] for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    roots = [node.module.split(".")[0]]
                for root in roots:
                    if root in available or root in missing:
                        continue
                    unknown = root in NEVER_BUNDLED if stdlib is None else root not in stdlib
                    if unknown:
                        missing[root] = (path, node.lineno)
    for root, (path, line) in sorted(missing.items()):
        certain = root in NEVER_BUNDLED
        lint.add("EXT075", "error" if (certain and lint.packaged) else "warn", path, line,
                 f"imports '{root}', which is not in bin/, bin/lib/ or lib/: "
                 + ("Splunk's Python does not ship it, so this fails with ImportError at runtime"
                    if certain else "do not rely on whatever Splunk's Python happens to bundle; versions change between releases"),
                 f"vendor it: python3 -m pip install --target bin/lib {('splunk-sdk' if root == 'splunklib' else root)} "
                 "and add bin/lib to sys.path before the import")


def scan_python(lint: Lint, path: Path, text: str) -> None:
    add = lambda rule, sev, line, msg, fix="": lint.add(rule, sev, path, line, msg, fix)  # noqa: E731
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        add("EXT070", "error", exc.lineno or 0, f"Python syntax error: {exc.msg}")
        return
    first = text.splitlines()[0] if text else ""
    if first.startswith("#!") and "python" in first and "env python3" not in first:
        add("EXT071", "warn", 1, "shebang names a specific interpreter; Splunk runs scripts with its own Python and Cloud ignores the shebang")
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = call_name(node)
            kwargs = {k.arg: k.value for k in node.keywords if k.arg}
            tail = name.rsplit(".", 1)[-1]
            if "verify" in kwargs and isinstance(kwargs["verify"], ast.Constant) and kwargs["verify"].value is False:
                add("SEC002", "error", node.lineno, "TLS certificate verification is disabled (verify=False)",
                    "verify against the system or a configured CA bundle; make it a setting only if it defaults to on")
            if name in {"ssl._create_unverified_context", "urllib3.disable_warnings", "requests.packages.urllib3.disable_warnings"}:
                add("SEC002", "error", node.lineno, f"{name}() switches off certificate checking or hides its warnings")
            if tail in {"system", "popen"} and name.startswith("os."):
                add("SEC004", "warn", node.lineno, f"{name}() runs through a shell: command injection if any part comes from events, tokens or settings",
                    "use subprocess.run([...], shell=False) with a fixed executable and validated arguments")
            if "shell" in kwargs and isinstance(kwargs["shell"], ast.Constant) and kwargs["shell"].value is True:
                add("SEC004", "warn", node.lineno, f"{name}(..., shell=True): command injection sink", "pass an argument list and drop shell=True")
            if name in {"eval", "exec", "execfile", "compile", "__import__"}:
                add("SEC005", "error" if name != "compile" else "warn", node.lineno,
                    f"{name}() on dynamic input is code execution; Cloud vetting rejects eval/execfile/__import__")
            if name in {"pickle.load", "pickle.loads", "cPickle.load", "cPickle.loads", "marshal.load", "marshal.loads",
                        "shelve.open", "dill.load", "dill.loads", "jsonpickle.decode"}:
                add("SEC005", "error", node.lineno, f"{name}(): deserialising untrusted data executes code", "use JSON")
            if name in {"yaml.load", "yaml.load_all"} and "Loader" not in kwargs and len(node.args) < 2:
                add("SEC005", "error", node.lineno, "yaml.load() without SafeLoader executes arbitrary constructors", "yaml.safe_load()")
            if name in {"tempfile.mktemp"}:
                add("SEC009", "warn", node.lineno, "tempfile.mktemp() is race-prone", "tempfile.mkstemp()/mkdtemp() under the dispatch or checkpoint dir")
            if name in {"xml.etree.ElementTree.fromstring", "ET.fromstring", "ElementTree.fromstring", "etree.fromstring",
                        "minidom.parseString", "xml.dom.minidom.parseString", "etree.parse", "lxml.etree.fromstring"}:
                add("SEC006", "info", node.lineno, f"{name}(): if the XML comes from a third party, parse it with defusedxml (entity expansion / XXE)")
            if name in {"socket.socket"} and any(isinstance(a, ast.Attribute) and a.attr == "SOCK_DGRAM" for a in node.args):
                add("SEC010", "error", node.lineno, "UDP socket: not permitted for apps on Splunk Cloud")
            if tail in {"debug", "info", "warning", "error", "exception", "critical", "log"}:
                leaked = logged_secret(node)
                if leaked:
                    add("SEC008", "warn", node.lineno, f"'{leaked}' is passed to a log call: secrets end up in _internal and in diags",
                        "log that a credential is present (bool(value)), never its value")
            if name in {"open", "io.open"} and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                target = node.args[0].value
                if target.startswith(("/etc/", "/root", "/home/", "/proc/", "/sys/")) or target.startswith("/tmp/"):
                    add("SEC007", "warn", node.lineno, f"open({target!r}): apps may only touch their own directory, var/log/splunk and their checkpoint dir")
            if tail in {"get", "post", "put", "delete", "request", "urlopen", "Request"}:
                for arg in list(node.args[:2]) + [v for k, v in kwargs.items() if k in {"url", "fullurl"}]:
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and arg.value.startswith("http://") \
                            and not re.match(r"http://(localhost|127\.0\.0\.1|\[::1\])", arg.value):
                        add("SEC003", "error", node.lineno, f"clear-text HTTP call to {arg.value[:60]}", "use https")
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            modules = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            for module in modules:
                root = module.split(".")[0]
                if root in {"pdb", "ipdb", "pydevd", "cProfile", "profile"}:
                    add("EXT072", "warn", node.lineno, f"debugging/profiling module '{root}' imported in shipped code")
                if root in {"M2Crypto", "Crypto"}:
                    add("SEC019", "warn", node.lineno, f"'{root}' is unmaintained/removed; use the 'cryptography' package")
                if root in {"telnetlib", "ftplib"}:
                    add("SEC003", "warn", node.lineno, f"'{root}' is a clear-text protocol")
        elif isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and node.value.value is False:
            for target in node.targets:
                if isinstance(target, ast.Attribute) and target.attr == "check_hostname":
                    add("SEC002", "error", node.lineno, "check_hostname = False disables TLS host name verification")
        elif isinstance(node, ast.Attribute) and node.attr == "CERT_NONE":
            add("SEC002", "error", node.lineno, "ssl.CERT_NONE disables certificate verification")
    weak_hash = re.search(r"hashlib\.(md5|sha1)\(", text)
    if weak_hash:
        add("SEC018", "info", text.count("\n", 0, weak_hash.start()) + 1,
            "MD5/SHA-1 in use: fine for checksums, not for anything security-relevant (FIPS deployments reject them)")
    fixed_splunkd = re.search(r"https?://(127\.0\.0\.1|localhost):8089", text)
    if fixed_splunkd:
        add("EXT083", "info", text.count("\n", 0, fixed_splunkd.start()) + 1,
            "splunkd address written into the code: the management port, scheme and bind address differ between installations; "
            "use the URI Splunk hands to the script (session or server.rest_uri in a REST handler, the input or search metadata elsewhere)")
    if re.search(r"(?m)^\s*print\(", text) and re.search(r"modularinput|Script\b", text) and "file=sys.stderr" not in text:
        add("EXT073", "warn", line_of(text, "print("), "print() in a modular input writes into the event stream; log through the logging module or EventWriter.log")
    if re.search(r"unset\s+LD_LIBRARY_PATH|os\.environ\.pop\(['\"]LD_LIBRARY_PATH", text):
        add("EXT074", "error", line_of(text, "LD_LIBRARY_PATH"), "do not unset LD_LIBRARY_PATH: Splunk's Python needs it to find its own libraries")
    if "system_authtoken" in text:
        add("SEC013", "warn", line_of(text, "system_authtoken"),
            "the code uses the system token (system_authtoken): what it does then runs as splunk-system-user, whoever made the request",
            "act with the caller's session token; where the system token is unavoidable, require a capability in restmap.conf "
            "and check it before every action that reads a secret or changes state")
    if "format_exc" in text and re.search(r"PersistentServerConnectionApplication|MConfigHandler|BaseRestHandler", text):
        add("SEC021", "info", line_of(text, "format_exc"),
            "a REST handler formats a traceback: make sure it goes to the log only and never into the response body")


def scan_js(lint: Lint, path: Path, text: str) -> None:
    if len(text) > 400_000 or max((len(line) for line in text.splitlines()[:50]), default=0) > 5000:
        return  # bundled / minified output: review the source, not the bundle
    rules = [
        (r"\beval\s*\(", "SEC011", "warn", "eval() in dashboard/visualization JavaScript"),
        (r"\bnew\s+Function\s*\(", "SEC011", "warn", "new Function() builds code from strings"),
        (r"document\.write\s*\(", "SEC011", "warn", "document.write() with dynamic content is an XSS sink"),
        (r"\.innerHTML\s*[+]?=(?!\s*[\"'`][^\"'`$]*[\"'`]\s*;)", "SEC011", "warn",
         "innerHTML is assigned a non-constant value: escape search results, tokens and anything fetched from a remote API first "
         "(SplunkVisualizationUtils.escapeHtml, _.escape) or use textContent"),
        (r"\.(html|append|prepend|after|before)\(\s*[^\"'`)\s][^)]*\+", "SEC011", "info",
         "jQuery .html()/.append() built by string concatenation: escape every dynamic part"),
        (r"<script[^>]+src=[\"'](https?:)?//", "SEC011", "error", "loads script from another origin; bundle dependencies in appserver/static"),
        (r"[\"'](\.\./)+(static/)?(js|build)/|/static/js/|/en-US/static/js", "SEC011", "warn",
         "imports Splunk Web's own files by path (hotlinking): they change with every release and AppInspect rejects it"),
        (r"localStorage\.setItem\([^)]*(?i:token|password|secret|session)", "SEC011", "warn", "stores a credential-like value in localStorage"),
        (r"(?i)telemetry", "SEC011", "info", "mentions telemetry: apps must not collect or send usage data without consent"),
        (r"[\"']http://(?!localhost|127\.0\.0\.1)", "SEC003", "warn", "clear-text http:// URL"),
    ]
    for pattern, rule, severity, message in rules:
        lines = sorted({text.count("\n", 0, match.start()) + 1 for match in re.finditer(pattern, text)})
        if not lines:
            continue
        if len(lines) > 1:  # one finding per rule and file, but say how many places there are to fix
            message += f" ({len(lines)} places: lines {', '.join(map(str, lines[:8]))}{' ...' if len(lines) > 8 else ''})"
        if "innerHTML" in pattern:
            if re.search(r"esc(ape)?_?html|_\.escape\b|DOMPurify|createTextNode|sanitize", text, re.I):
                severity = "info"  # a lead to check, not a probable defect
                message += "; the file has an escaping helper: check that every dynamic part goes through it"
            else:
                message += "; nothing in this file escapes HTML"
        lint.add(rule, severity, path, lines[0], message)


def scan_shell(lint: Lint, path: Path, text: str) -> None:
    rules = [
        (r"\bsudo\b|\bsu\s+-|\buseradd\b|\bgroupadd\b|\bchown\s+root", "SEC010", "error", "privilege manipulation (sudo/su/useradd)"),
        (r"\brm\s+-[a-z]*r[a-z]*f?\s+(/|\$SPLUNK_HOME/?(\s|$)|~)", "SEC010", "error", "destructive rm on a broad path"),
        (r"\b(shutdown|halt|reboot|mkfs|dd\s+if=)\b", "SEC010", "error", "destructive system command"),
        (r"/dev/tcp/|\bnc\s+-[a-z]*e\b|bash\s+-i\s+>&|\bsocat\b.*exec", "SEC010", "error", "reverse-shell pattern"),
        (r"\bkill(all)?\s+-?9?\s", "SEC010", "warn", "kills processes: apps may only manage processes they started"),
        (r"\b(curl|wget)\b[^\n]*\|\s*(ba)?sh", "SEC010", "error", "downloads and executes code at runtime"),
        (r"\bsplunk\s+(restart|stop)\b", "SEC010", "error", "restarts or stops Splunk"),
        (r"\bcurl\b[^\n]*(-k\b|--insecure)|\bwget\b[^\n]*--no-check-certificate", "SEC002", "error", "TLS verification disabled in a shell call"),
    ]
    for pattern, rule, severity, message in rules:
        match = re.search(pattern, text)
        if match:
            lint.add(rule, severity, path, text.count("\n", 0, match.start()) + 1, message, cloud_only=False)


# --------------------------------------------------------------------------- AppInspect mirror

# Simple XML that newer Splunk versions dropped; each maps to an AppInspect "deprecated feature" check.
DEPRECATED_XML = [
    (r"<list\b", "<list> was removed in Splunk 6.5; use a table or an HTML panel"),
    (r"<populatingSearch\b|<populatingSavedSearch\b", "<populatingSearch>/<populatingSavedSearch> are deprecated; use <search> inside the input"),
    (r"<searchTemplate\b|<searchString\b|<searchName\b|<searchPostProcess\b",
     "<searchTemplate>, <searchString>, <searchName> and <searchPostProcess> are deprecated; use <search><query>"),
    (r"<seed\b", "<seed> is deprecated; use <initialValue>"),
    (r"<row\b[^>]*\bgrouping\s*=", "the grouping attribute of <row> is deprecated; use <panel>"),
    (r"<option\s+name=[\"']previewResults[\"']", "the previewResults option is deprecated"),
    (r"<option\s+name=[\"']displayRowNumbers[\"']", "displayRowNumbers is no longer supported"),
    (r"<option\s+name=[\"']refresh\.auto\.interval[\"']", "refresh.auto.interval is deprecated; use <refresh> in the <search>"),
    (r"<option\s+name=[\"']height[\"']>\s*\d+px", "the height option takes an integer, not a value with 'px'"),
    (r"<option\s+name=[\"'](additionalClass|afterLabel|beforeLabel|classField|linkFields|linkSearch|linkView)[\"']",
     "deprecated <single> option"),
    (r"<option\s+name=[\"']charting\.axisLabelsY\.majorTickSize[\"']", "deprecated chart option"),
    (r"<module\s+name=", "Advanced XML (<module>) was removed; rebuild the view as Simple XML or Dashboard Studio"),
]
DEPRECATED_JS = [
    (r"splunkjs/mvc/(d3chart/)?d3chartview|splunkjs/mvc/googlemapsview", "d3chartview / googlemapsview are removed"),
    (r"splunkjs/mvc/headerview|splunkjs/mvc/footerview", "headerview / footerview are replaced by LayoutView"),
    (r"splunkjs/mvc/djangoauth|django\.setup|splunkdj", "Django bindings are removed"),
]
DEPRECATED_SPL = {"findtypes": "the findtypes command is deprecated", "crawl": "the crawl command is removed",
                  "input": "the input command is deprecated"}


def check_compat(lint: Lint) -> None:
    """Checks AppInspect makes that the other groups do not: mostly deprecated or Cloud-denied features."""
    app = lint.app
    server = lint.conf("server")
    if server and "shclustering" in server.stanzas:
        for key, option in server.stanzas["shclustering"].options.items():
            if key.startswith("conf_replication_include.") and key.split(".", 1)[1] in STANDARD_CONFS:
                # AppInspect 4.4.1 accepts any conf_replication_include.* line, so this is advice, not a vetting failure.
                lint.add("CONF004", "warn", server.path, option.line,
                         f"{key}: conf_replication_include is for the app's own custom conf files; whether Splunk's own "
                         f"{key.split('.', 1)[1]}.conf is replicated is the platform's decision, and an app that sets it "
                         "changes that for the whole search head cluster")
    authorize = lint.conf("authorize")
    if authorize:
        for name, stanza in authorize.stanzas.items():
            if name.startswith("role_o11y_"):
                lint.add("CONF006", "error", authorize.path, stanza.line, f"[{name}]: observability roles must not be defined by an app",
                         cloud_only=True)
            for key, option in stanza.options.items():
                if key.startswith("o11y_"):
                    lint.add("CONF006", "error", authorize.path, option.line, f"[{name}] {key}: o11y capabilities must not be set by an app",
                             cloud_only=True)
                if key == "grantableRoles" and name[len("role_"):] in BUILTIN_ROLES:
                    lint.add("CONF006", "error", authorize.path, option.line,
                             f"[{name}] grantableRoles changes what a built-in role may hand out: privilege escalation", cloud_only=True)
    authentication = lint.conf("authentication")
    if authentication:
        for name, stanza in authentication.stanzas.items():
            if not name.lower().startswith(("rolemap_", "usertorolemap_")):
                lint.add("CONF015", "error", authentication.path, stanza.line,
                         f"[{name}]: an app's authentication.conf may contain role-mapping stanzas only", cloud_only=True)
            for key, option in stanza.options.items():
                if "splunk-system-role" in option.value or key == "splunk-system-role":
                    lint.add("CONF015", "error", authentication.path, option.line, "nothing may be mapped to splunk-system-role")
                if key == "signedAssertion" and not truthy(option.value):
                    lint.add("CONF015", "error", authentication.path, option.line, "SAML signedAssertion must not be switched off")
    visualizations = lint.conf("visualizations")
    if visualizations:
        for name, stanza in visualizations.stanzas.items():
            if name == "default":
                continue
            folder = app / "appserver" / "static" / "visualizations" / name
            if not folder.is_dir():
                lint.add("EXT078", "error", visualizations.path, stanza.line,
                         f"[{name}] has no folder appserver/static/visualizations/{name}/: the visualization is never offered")
            elif not (folder / "visualization.js").is_file():
                lint.add("EXT078", "warn", visualizations.path, stanza.line,
                         f"appserver/static/visualizations/{name}/visualization.js is missing: build the visualization before packaging")
            if not re.fullmatch(r"[a-z0-9_]+", name):
                lint.add("EXT078", "warn", visualizations.path, stanza.line,
                         f"visualization name '{name}' should use lowercase letters, digits and underscores only")
    transforms = lint.conf("transforms")
    if transforms:
        for name, stanza in transforms.stanzas.items():
            dest = stanza.get("DEST_KEY").strip()
            if dest == "queue" and "nullqueue" in stanza.get("FORMAT").lower():
                lint.add("CONF017", "warn", transforms.path, stanza.line,
                         f"[{name}] sends events to nullQueue: they are deleted before indexing wherever this transform is applied",
                         "ship it only when dropping data is the app's stated purpose, bound to the app's own sourcetype, and documented")
            elif dest.lower() in {"_metadata:index", "metadata:host", "metadata:source", "metadata:sourcetype"}:
                lint.add("CONF017", "info", transforms.path, stanza.line,
                         f"[{name}] rewrites {dest}: it redirects or renames events at index time; make sure it applies to the app's own data only")
    if lint.app_id and lint.app_id[0].isdigit():
        lint.add("APP001", "error", app / "default" / "app.conf", 0, f"app id '{lint.app_id}' must not start with a digit")
    saved = lint.conf("savedsearches")
    if saved:
        for name, stanza in saved.stanzas.items():
            if name == "default":
                continue
            if stanza.get("alert.suppress.period") and not truthy(stanza.get("alert.suppress")):
                lint.add("EXT069", "warn", saved.path, stanza.line_of("alert.suppress.period"),
                         f"'{name}' sets alert.suppress.period without alert.suppress = 1: throttling is not active")
            spl_text = stanza.get("search")
            for field in [f.strip() for f in stanza.get("alert.suppress.fields").split(",") if f.strip()]:
                if spl_text and field not in spl_text and "*" not in field:
                    lint.add("EXT069", "info", saved.path, stanza.line_of("alert.suppress.fields"),
                             f"'{name}' throttles on the field '{field}', which the search text never mentions: check that the search returns it")
            if truthy(stanza.get("auto_summarize")):
                lint.add("EXT079", "warn" if not stanza.get("auto_summarize.dispatch.earliest_time") else "info",
                         saved.path, stanza.line_of("auto_summarize"),
                         f"'{name}' ships with report acceleration on: every instance builds and stores a summary; "
                         "ship it off, or at least set auto_summarize.dispatch.earliest_time and document the cost")
            script = stanza.get("action.script.filename")
            if script.endswith(".js"):
                lint.add("EXT013", "error", saved.path, stanza.line_of("action.script.filename"),
                         f"'{name}' runs a JavaScript script; the bundled Node.js is removed in Splunk 10")
    inputs = lint.conf("inputs")
    if inputs:
        for name, stanza in inputs.stanzas.items():
            if name.startswith("script://") and name.rstrip().endswith(".js"):
                lint.add("EXT013", "error", inputs.path, stanza.line, f"[{name}] runs a JavaScript script; the bundled Node.js is removed in Splunk 10")
    alerts = lint.conf("alert_actions")
    if alerts:
        for name, stanza in alerts.stanzas.items():
            args = [k for k in stanza.options if k.startswith("alert.execute.cmd.arg.")]
            if args:
                lint.add("EXT034", "info", alerts.path, stanza.line_of(args[0]),
                         f"[{name}] passes fixed arguments to its script ({len(args)}); AppInspect sends this to manual review")
    props = lint.conf("props")
    if props:
        for name, stanza in props.stanzas.items():
            if "unarchive_cmd" in stanza.options:
                lint.add("CONF016", "error", props.path, stanza.line_of("unarchive_cmd"),
                         f"[{name}] unarchive_cmd runs a program on ingested files and is not allowed", cloud_only=True)
    valid_tls = {"tls1.2", "tls1.3"}
    default_dir = app / "default"
    for conf_path in sorted(default_dir.glob("*.conf")) if default_dir.is_dir() else []:
        conf = lint.conf(conf_path.stem) or parse_conf(conf_path)
        for stanza in conf.stanzas.values():
            for key, option in stanza.options.items():
                if key in {"sslVersions", "sslVersionsForClient"} or key.endswith((".sslVersions", ".sslVersionsForClient")):
                    bad = {v.strip() for v in option.value.split(",") if v.strip()} - valid_tls
                    if bad:
                        lint.add("SEC002", "error", conf_path, option.line,
                                 f"{key} = {option.value}: only tls1.2 and tls1.3 are accepted; {', '.join(sorted(bad))} "
                                 "is rejected (Splunk 10 ships OpenSSL 3)")
    for path in sorted(lint.files()):
        if lint.is_vendored(path):
            continue
        suffix = path.suffix.lower()
        if suffix == ".xml" and "data" in path.parts:
            text = lint.read(path)
            for pattern, message in DEPRECATED_XML:
                match = re.search(pattern, text)
                if match:
                    lint.add("UI011", "warn", path, text.count("\n", 0, match.start()) + 1, message)
        elif suffix in {".js", ".html", ".xml"} and "appserver" in path.parts and "build" not in path.parts:
            # appserver/static/js/build is a generated bundle (UCC, @splunk/create): not the author's code
            text = lint.read(path)
            for pattern, message in DEPRECATED_JS:
                match = re.search(pattern, text)
                if match:
                    lint.add("UI011", "warn", path, text.count("\n", 0, match.start()) + 1, message)
        if suffix in {".py", ".js", ".conf", ".xml"}:
            text = lint.read(path)
            match = re.search(r"apps/appinstall", text)
            if match:
                lint.add("EXT076", "warn", path, text.count("\n", 0, match.start()) + 1,
                         "the apps/appinstall endpoint is removed; apps must not install other apps")
        if suffix in {".conf", ".xml"} and path.name not in {"searchbnf.conf", "commands.conf"}:
            text = lint.read(path)
            for command, message in DEPRECATED_SPL.items():
                match = re.search(r"\|\s*" + command + r"\b(?!\s*=)", text)
                if match:
                    lint.add("EXT067", "warn", path, text.count("\n", 0, match.start()) + 1, message)
    if any(app.rglob("*.spl2")) or (app / "default" / "data" / "spl2").is_dir():
        lint.add("EXT077", "info", "", 0,
                 "the app contains SPL2 modules: this linter does not check them; AppInspect does (for example it rejects @run_as_owner)")
    check_other_apps(lint)
    check_java_archives(lint)
    check_unused_settings(lint)


def check_unused_settings(lint: Lint) -> None:
    """Settings of the app's own conf files that nothing in the app mentions: dead, or read under another name."""
    custom = [p for p in sorted((lint.app / "default").glob("*.conf")) if p.stem not in STANDARD_CONFS]
    if not custom:
        return
    corpus, size = [], 0
    for path in lint.files():
        readable = path.suffix.lower() in {".py", ".js", ".jsx", ".ts", ".tsx", ".xml", ".html", ".sh", ".json"}
        searches = path.name in {"savedsearches.conf", "macros.conf", "alert_actions.conf", "inputs.conf", "restmap.conf"}
        if (readable or searches) and not lint.is_vendored(path) and size < 20_000_000:
            text = lint.read(path, limit=3_000_000)
            corpus.append(text)
            size += len(text)
    haystack = "\n".join(corpus)
    for conf_path in custom:
        keys = {key: option.line for stanza in parse_conf(conf_path).stanzas.values() for key, option in stanza.options.items()}
        if not keys or len(keys) > 150:
            continue
        unused = [key for key in keys if not re.search(r"(?<![A-Za-z0-9_])" + re.escape(key) + r"(?![A-Za-z0-9_])", haystack)]
        if unused and len(unused) < len(keys):  # when no key is found at all, the code reads the file generically
            lint.add("CONF018", "info", conf_path, keys[unused[0]],
                     f"{len(unused)} setting(s) appear in no code, view or search of the app "
                     f"({', '.join(unused[:8])}{' ...' if len(unused) > 8 else ''}): unused, or read under another name")


OTHER_APP_PATH = re.compile(r"etc[/\\]+(?:apps|slave-apps|peer-apps|manager-apps|deployment-apps)[/\\]+([A-Za-z0-9_][A-Za-z0-9_.\-]*)")


def check_other_apps(lint: Lint) -> None:
    """Code that reads or writes inside another app's directory breaks when that app is renamed, disabled or re-permissioned."""
    own = {lint.app.name.lower(), lint.app_id.lower()}
    bin_dirs = lint.bin_dirs()
    for path in sorted(lint.files()):
        if path.suffix.lower() not in {".py", ".sh", ".ps1", ".js", ".bat", ".cmd"} or lint.is_vendored(path):
            continue
        if not any(d in path.parents for d in bin_dirs):
            continue
        text = lint.read(path)
        for match in OTHER_APP_PATH.finditer(text):
            if match.group(1).lower() not in own:
                lint.add("EXT080", "warn", path, text.count("\n", 0, match.start()) + 1,
                         f"path into another app's directory ({match.group(0)}): keep what the app needs inside the app, "
                         "or read the other app's data through REST")
                break


def log4j_version(name: str):
    match = re.search(r"log4j-core-(\d+)\.(\d+)(?:\.(\d+))?", name)
    return tuple(int(part or 0) for part in match.groups()) if match else None


def check_java_archives(lint: Lint) -> None:
    """AppInspect fails apps that bundle a Log4j 2 vulnerable to CVE-2021-44228 or CVE-2021-45046; nothing else here reads jars."""
    archives = [p for p in sorted(lint.files()) if p.suffix.lower() in {".jar", ".war", ".ear"}]
    if not archives:
        return
    hits: list[tuple[Path, str]] = []
    for path in archives:
        candidates = [path.name]
        try:
            with zipfile.ZipFile(path) as outer:
                names = outer.namelist()[:50_000]
                for inner in [n for n in names if n.lower().endswith(".jar")][:200]:
                    candidates.append(inner.rsplit("/", 1)[-1])
                    if outer.getinfo(inner).file_size <= 50_000_000:
                        with zipfile.ZipFile(io.BytesIO(outer.read(inner))) as nested:
                            if any(n.endswith("log4j/core/lookup/JndiLookup.class") for n in nested.namelist()[:50_000]):
                                hits.append((path, inner.rsplit("/", 1)[-1]))
                if any(n.endswith("log4j/core/lookup/JndiLookup.class") for n in names):
                    hits.append((path, path.name))
        except (zipfile.BadZipFile, OSError, RuntimeError, KeyError):
            lint.add("SEC020", "warn", path, 0, "Java archive that could not be opened as a zip: check by hand what it is")
            continue
        for name in candidates:
            version = log4j_version(name)
            fixed_branch = version is not None and (version[:2] == (2, 12) and version >= (2, 12, 2)
                                                    or version[:2] == (2, 3) and version >= (2, 3, 1))
            if version and (2, 0, 0) <= version < (2, 16, 0) and not fixed_branch:
                lint.add("SEC020", "error", path, 0,
                         f"{name}: Log4j {'.'.join(map(str, version))} is vulnerable to Log4Shell (CVE-2021-44228 / CVE-2021-45046); "
                         "AppInspect fails the app")
    for path, name in hits:
        if not any(f["rule"] == "SEC020" and f["severity"] == "error" and f["file"] == path.relative_to(lint.app).as_posix()
                   for f in lint.findings):
            lint.add("SEC020", "warn", path, 0,
                     f"{name} contains Log4j 2 core (JndiLookup.class): confirm it is a fixed release; AppInspect fails vulnerable ones")
    lint.add("SEC020", "info", "", 0,
             f"{len(archives)} Java archive(s) bundled ({', '.join(p.name for p in archives[:5])}{' ...' if len(archives) > 5 else ''}): "
             "this linter does not audit Java dependencies; list what each contains and check it against known vulnerabilities")


# --------------------------------------------------------------------------- comparison with the previous release

def compare_with_previous(lint: Lint, previous: Path) -> None:
    """What the new release no longer has. An upgrade keeps users' local settings, so a vanished name breaks them."""
    new = lint.app

    def stanzas(conf_path: Path) -> set:
        return {name for name in parse_conf(conf_path).stanzas if name != "default"} if conf_path.is_file() else set()

    def version_of(root: Path) -> "tuple[tuple, str]":
        conf = parse_conf(root / "default" / "app.conf") if (root / "default" / "app.conf").is_file() else None
        text = ""
        build = ""
        if conf:
            for section in ("launcher", "id"):
                if section in conf.stanzas and conf.stanzas[section].get("version"):
                    text = conf.stanzas[section].get("version").strip()
                    break
            if "install" in conf.stanzas:
                build = conf.stanzas["install"].get("build").strip()
        return tuple(int(n) for n in re.findall(r"\d+", text)[:3]), build

    old_default = previous / "default"
    for conf_path in sorted(old_default.glob("*.conf")) if old_default.is_dir() else []:
        gone = sorted(stanzas(conf_path) - stanzas(new / "default" / conf_path.name))
        if gone:
            where = new / "default" / conf_path.name
            lint.add("REL001", "warn", where if where.is_file() else "", 0,
                     f"{len(gone)} stanza(s) of {conf_path.name} from the previous release are gone: "
                     f"{', '.join(gone[:8])}{' ...' if len(gone) > 8 else ''}",
                     "keep them, or disable them for one release first; say so in the release notes")
    for folder, label in (("default/data/ui/views", "view"), ("default/data/ui/nav", "navigation file"), ("lookups", "lookup file"),
                          ("default/data/models", "data model"), ("README", "spec file")):
        before = {p.name for p in (previous / folder).glob("*") if p.is_file()} if (previous / folder).is_dir() else set()
        after = {p.name for p in (new / folder).glob("*") if p.is_file()} if (new / folder).is_dir() else set()
        gone = sorted(before - after)
        if gone:
            lint.add("REL001", "warn", "", 0,
                     f"{len(gone)} {label}(s) from the previous release are gone: {', '.join(gone[:8])}{' ...' if len(gone) > 8 else ''}",
                     "a bookmark, saved search or user setting may still point at them")
    def running(root: Path) -> dict:
        path = root / "default" / "savedsearches.conf"
        if not path.is_file():
            return {}
        return {name: truthy(stanza.get("enableSched")) and not truthy(stanza.get("disabled"))
                for name, stanza in parse_conf(path).stanzas.items() if name != "default"}

    before, after = running(previous), running(new)
    for now_on, what in ((True, "enabled"), (False, "disabled")):
        names = sorted(name for name in after if name in before and after[name] is now_on and before[name] is not now_on)
        if names:
            lint.add("REL003", "warn", new / "default" / "savedsearches.conf", 0,
                     f"{len(names)} scheduled search(es) ship {what} now and did not in the previous release "
                     f"({', '.join(names[:6])}{' ...' if len(names) > 6 else ''}): the upgrade switches them on every installation "
                     "that has no local override", "name them in the release notes")
    old_lookups, new_lookups = previous / "lookups", new / "lookups"
    if old_lookups.is_dir() and new_lookups.is_dir():
        changed = sorted(p.name for p in new_lookups.glob("*.csv")
                         if (old_lookups / p.name).is_file() and p.read_bytes() != (old_lookups / p.name).read_bytes())
        if changed:
            lint.add("REL003", "info", "", 0,
                     f"{len(changed)} lookup file(s) changed content since the previous release ({', '.join(changed[:6])}"
                     f"{' ...' if len(changed) > 6 else ''}): an upgrade on Splunk Cloud keeps the installed copy, so existing "
                     "installations do not get the new rows", "if the new content matters, deliver it another way and say so in the release notes")
    (old_version, old_build), (new_version, new_build) = version_of(previous), version_of(new)
    if old_version and new_version and new_version <= old_version:
        lint.add("REL002", "error", new / "default" / "app.conf", 0,
                 f"version {'.'.join(map(str, new_version))} is not higher than the previous release "
                 f"({'.'.join(map(str, old_version))}): Splunkbase and Splunk Cloud refuse it")
    if old_build.isdigit() and new_build.isdigit() and int(new_build) <= int(old_build):
        lint.add("REL002", "warn", new / "default" / "app.conf", 0,
                 f"[install] build {new_build} is not higher than the previous release ({old_build}): browsers keep the old static files")


# --------------------------------------------------------------------------- driver

CHECKS = {
    "app": check_app_conf,       # first: establishes the app id other rules use
    "pkg": check_package,
    "meta": check_meta,
    "conf": check_confs,
    "ext": check_extensions,
    "ui": check_ui,
    "sec": check_security,
    "compat": check_compat,      # deprecated and Cloud-denied features that AppInspect also checks
}


def safe_extract(archive: Path, dest: Path) -> "tuple[Path, list[str]]":
    """Extract a package and return (app directory, stray entries at the archive root).

    Stray entries (macOS '._<app>' AppleDouble files, '__MACOSX', dotfiles) are reported
    as a finding instead of stopping the run: the rest of the app still gets linted.
    """
    with tarfile.open(archive) as tar:
        members = tar.getmembers()
        names = [m.name[2:] if m.name.startswith("./") else m.name for m in members]
        all_tops = {name.split("/", 1)[0] for name in names if name and name != "."}
        stray = sorted(t for t in all_tops if t.startswith(".") or t == "__MACOSX")
        tops = all_tops - set(stray)
        for member in members:
            target = (dest / member.name).resolve()
            if dest.resolve() not in target.parents and target != dest.resolve():
                raise ValueError(f"archive member escapes the extraction directory: {member.name}")
            if member.issym() or member.islnk():
                raise ValueError(f"archive contains a link: {member.name}")
        try:
            tar.extractall(dest, filter="data")            # Python 3.12+
        except TypeError:
            tar.extractall(dest)                           # members were validated above
    if len(tops) != 1:
        raise ValueError(f"package must contain exactly one top-level directory, found {sorted(all_tops)}")
    return dest / tops.pop(), stray


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Static preflight for a Splunk app.")
    parser.add_argument("app", type=Path, help="app directory or .tgz/.tar.gz/.spl package")
    parser.add_argument("--target", choices=["cloud", "enterprise"], default="cloud",
                        help="cloud (default) applies Splunk Cloud / Splunkbase rules as errors")
    parser.add_argument("--only", default="", help="comma-separated groups: " + ",".join(CHECKS))
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--strict", action="store_true", help="exit 1 on warnings too")
    parser.add_argument("--previous", type=Path, metavar="PATH",
                        help="previous release (directory or package): report stanzas, views and lookups that disappeared")
    args = parser.parse_args(argv[1:])

    tmp = None
    target_path: Path = args.app
    packaged = False
    stray_roots: list[str] = []
    if target_path.is_file():
        tmp = tempfile.TemporaryDirectory(prefix="splunk-lint-")
        try:
            target_path, stray_roots = safe_extract(target_path, Path(tmp.name))
        except (tarfile.TarError, ValueError, OSError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        packaged = True
    elif not target_path.is_dir():
        print(f"ERROR: {target_path} is neither a directory nor a package", file=sys.stderr)
        return 2
    target_path = target_path.resolve()

    lint = Lint(target_path, args.target, packaged)
    if packaged:
        # macOS tar stores extended attributes as '._<name>' files. Report them once and take them
        # out of the extracted copy, or each one shows up again as a broken conf, view or script.
        apple_double = sorted(p for p in target_path.rglob("._*") if p.is_file())
        if apple_double:
            sample = ", ".join(p.relative_to(target_path).as_posix() for p in apple_double[:3])
            lint.add("PKG018", "error", "", 0,
                     f"{len(apple_double)} macOS AppleDouble file(s) inside the package (e.g. {sample}): hidden files fail "
                     "vetting, and the ones next to conf files and views are read as broken conf files and views",
                     "build with package_app.py, or with COPYFILE_DISABLE=1 tar ...; the remaining checks ignore these files")
            for path in apple_double:
                path.unlink()
    if stray_roots:
        lint.add("PKG018", "error", "", 0,
                 f"the archive has {len(stray_roots)} entr{'y' if len(stray_roots) == 1 else 'ies'} next to the app folder "
                 f"({', '.join(stray_roots[:4])}): a package must contain exactly one top-level directory, and AppInspect "
                 "stops at this before running any other check",
                 "these are macOS metadata files added by tar; build with package_app.py, or with COPYFILE_DISABLE=1 tar ...")
    wanted = [g.strip() for g in args.only.split(",") if g.strip()] or list(CHECKS)
    unknown = [g for g in wanted if g not in CHECKS]
    if unknown:
        print(f"ERROR: unknown group(s) {unknown}; choose from {list(CHECKS)}", file=sys.stderr)
        return 2
    if "app" not in wanted:
        conf = lint.conf("app")
        if conf and conf.stanzas.get("package"):
            lint.app_id = conf.stanzas["package"].get("id")
    for group in CHECKS:
        if group in wanted:
            try:
                CHECKS[group](lint)
            except Exception as exc:  # noqa: BLE001 - one broken rule group must not hide the others
                lint.add("LINT000", "warn", "", 0, f"rule group '{group}' crashed: {type(exc).__name__}: {exc}")
    previous_tmp = None
    if args.previous:
        previous_path: Path = args.previous
        try:
            if previous_path.is_file():
                previous_tmp = tempfile.TemporaryDirectory(prefix="splunk-lint-prev-")
                previous_path, _ = safe_extract(previous_path, Path(previous_tmp.name))
                for debris in list(previous_path.rglob("._*")):
                    if debris.is_file():
                        debris.unlink()
            if not (previous_path / "default").is_dir():
                raise ValueError(f"{args.previous} has no default/ directory")
            compare_with_previous(lint, previous_path)
        except (tarfile.TarError, ValueError, OSError) as exc:
            lint.add("LINT000", "warn", "", 0, f"--previous could not be read: {exc}")
    findings = sorted(lint.findings, key=lambda f: (SEVERITY_ORDER[f["severity"]], f["file"], f["line"], f["rule"]))
    counts = {s: sum(1 for f in findings if f["severity"] == s) for s in SEVERITY_ORDER}
    if args.json:
        print(json.dumps({"app": lint.app_id, "target": args.target, "packaged": packaged, "counts": counts,
                          "findings": findings}, indent=2))
    else:
        for finding in findings:
            where = finding["file"] + (f":{finding['line']}" if finding["line"] else "")
            print(f"{finding['severity'].upper():5} {finding['rule']:8} {where or '-'}\n      {finding['message']}")
            if finding["fix"]:
                print(f"      fix: {finding['fix']}")
        print(f"\n{lint.app_id or target_path.name}: {counts['error']} error(s), {counts['warn']} warning(s), "
              f"{counts['info']} info  [target={args.target}{', packaged' if packaged else ''}]")
        if not counts["error"]:
            print("No blocking findings. This is a preflight, not a verdict: run AppInspect and test on a real instance next.")
    if tmp:
        tmp.cleanup()
    if previous_tmp:
        previous_tmp.cleanup()
    if counts["error"] or (args.strict and counts["warn"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

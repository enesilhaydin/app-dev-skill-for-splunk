#!/usr/bin/env python3
"""Create a Splunk app skeleton that starts out AppInspect-clean.

    python3 scaffold_app.py <parent_dir> --id acme_widget --label "Acme Widget" \
        --author "Acme Inc" --description "Collects and visualises Acme Widget events." \
        [--python 3.13 | --python 3.9,3.13] [--splunkbase] \
        [--modinput events] [--command score] [--rest status] [--alert notify] \
        [--conf settings] [--kvstore state]

Each optional component adds the conf stanza, the code stub, the spec file and
the metadata it needs, wired the way the platform, AppInspect and Splunk Cloud
vetting expect (see references/rules.md). Component names are prefixed with the
app id, because modular input schemes, search commands, alert actions, roles
and capabilities share one global namespace per Splunk instance.

Nothing is installed or downloaded. Python stubs import `splunklib` from
bin/lib, so vendor it before the first run (the command is printed at the end).
Existing files are never overwritten: the script refuses to write into a
non-empty app directory unless --force is given, and then only adds new files.
"""
from __future__ import annotations

import argparse
import re
import struct
import sys
import zlib
from pathlib import Path

ID_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_\-]*$")


def png(width: int, height: int, rgb=(0x1A, 0x6E, 0x8E)) -> bytes:
    """A flat-colour placeholder PNG, so the icon files exist with the right dimensions."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    row = b"\x00" + bytes(rgb) * width
    raw = row * height
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def render(template: str, values: dict[str, str]) -> str:
    out = template
    for key, value in values.items():
        out = out.replace(f"@@{key}@@", value)
    return out.lstrip("\n")


# --------------------------------------------------------------------------- templates

APP_CONF = """
# Identity. [package] id, [id] name and the folder name must be identical.
[id]
name = @@APP_ID@@
version = 1.0.0

[launcher]
author = @@AUTHOR@@
description = @@DESCRIPTION@@
version = 1.0.0

[package]
id = @@APP_ID@@
check_for_updates = @@CHECK_UPDATES@@

[install]
# Splunk flips is_configured after setup; it must ship as false.
is_configured = false
# Bump build together with version on every release (cache-busts static assets).
build = 1

[ui]
is_visible = true
label = @@LABEL@@
@@TRIGGERS@@"""

DEFAULT_META = """
# Who may read and write this app's objects, and what other apps can see.
# Keep the app-wide export at "none" and export single object types on purpose:
# a global export puts every object into every other app's namespace.
[]
access = read : [ * ], write : [ admin, sc_admin ]
export = none
@@META_EXTRA@@"""

README = """
# @@LABEL@@

@@DESCRIPTION@@

## Requirements

- Splunk Enterprise or Splunk Cloud Platform: <supported versions>
- Python used by the extension points: @@PYTHON@@
- Dependencies: <other apps/add-ons this app needs, with versions>

## Installation

Where to install in a distributed deployment:

| Tier | Install? | Why |
|---|---|---|
| Search head | <yes/no> | dashboards, searches, commands, alert actions |
| Indexer | <yes/no> | index-time props/transforms |
| Heavy forwarder / IDM | <yes/no> | data inputs |

## Configuration

<Steps after install: setup page, credentials, inputs, index macro `@@APP_ID@@_index`.>

## What it ships

<Sourcetypes, saved searches (with schedule), lookups, roles/capabilities, outbound connections.>

## Troubleshooting

`index=_internal source=*@@APP_ID@@*` shows this app's own logs.

## Support

<Contact or issue tracker.>
"""

NAV = """
<nav search_view="search">
  <view name="@@APP_ID@@_overview" default="true" />
  <view name="search" />
</nav>
"""

OVERVIEW = """
<dashboard version="1.1" theme="light">
  <label>@@LABEL@@ Overview</label>
  <description>Starting point. Replace with real panels.</description>
  <row>
    <panel>
      <title>Events over time</title>
      <chart>
        <search>
          <query>`@@APP_ID@@_index` | timechart count</query>
          <earliest>-24h@h</earliest>
          <latest>now</latest>
        </search>
        <option name="charting.chart">column</option>
      </chart>
    </panel>
  </row>
</dashboard>
"""

MACROS = """
# One place to say where this app's data lives. Never ship index=*: the admin
# points this macro at the right index during setup.
[@@APP_ID@@_index]
definition = index=main
iseval = 0
"""

BOOTSTRAP = '''
import os
import sys

# Splunk does not put bin/lib on sys.path. Do it before importing anything vendored.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
'''

LOGGING_HELPER = '''
"""Logging for @@APP_ID@@ scripts.

Writes to $SPLUNK_HOME/var/log/splunk/@@APP_ID@@.log, which Splunk indexes into
_internal (search: index=_internal source=*@@APP_ID@@.log). Falls back to stderr
when run by hand outside Splunk. Never pass secrets, session keys or raw payloads
to the logger.
"""
import logging
import logging.handlers
import os
import sys

APP_ID = "@@APP_ID@@"


def get_logger(name: str, level: int = logging.INFO) -> logging.Logger:
    logger = logging.getLogger(f"{APP_ID}.{name}")
    if logger.handlers:
        return logger
    logger.setLevel(level)
    logger.propagate = False
    formatter = logging.Formatter(
        "%(asctime)s %(levelname)s pid=%(process)d component=%(name)s %(message)s")
    splunk_home = os.environ.get("SPLUNK_HOME")
    handler: logging.Handler
    if splunk_home:
        path = os.path.join(splunk_home, "var", "log", "splunk", f"{APP_ID}.log")
        handler = logging.handlers.RotatingFileHandler(path, maxBytes=10_000_000, backupCount=5)
    else:
        handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    return logger
'''

MODINPUT_PY = '''
"""Modular input @@SCHEME@@: pulls records from an HTTPS API into Splunk."""
@@BOOTSTRAP@@
import hashlib
import json
import time

from splunklib import client  # noqa: E402
from splunklib.modularinput import Argument, Event, Scheme, Script  # noqa: E402

from @@APP_ID@@_logging import get_logger  # noqa: E402

APP_ID = "@@APP_ID@@"
logger = get_logger("@@SCHEME@@")


class Input(Script):
    def get_scheme(self):
        scheme = Scheme("@@LABEL@@: @@NAME@@")
        scheme.description = "Collects @@NAME@@ from the @@LABEL@@ API."
        scheme.use_external_validation = True      # run validate_input() before saving
        scheme.use_single_instance = False         # one process per configured input

        base_url = Argument("base_url")
        base_url.title = "API base URL"
        base_url.description = "Must start with https://"
        base_url.data_type = Argument.data_type_string
        base_url.required_on_create = True
        scheme.add_argument(base_url)

        credential = Argument("credential_name")
        credential.title = "Credential name"
        credential.description = "Name of the secret stored for this app (realm @@APP_ID@@)"
        credential.data_type = Argument.data_type_string
        credential.required_on_create = True
        scheme.add_argument(credential)
        return scheme

    def validate_input(self, definition):
        url = (definition.parameters.get("base_url") or "").strip()
        if not url.lower().startswith("https://"):
            raise ValueError("base_url must start with https://")

    def stream_events(self, inputs, ew):
        checkpoint_dir = inputs.metadata.get("checkpoint_dir", "")
        for stanza, params in inputs.inputs.items():
            try:
                self.collect(stanza, params, checkpoint_dir, ew)
            except Exception:  # keep other inputs running; the traceback goes to the app log
                logger.exception("collection failed input=%s", stanza)

    def collect(self, stanza, params, checkpoint_dir, ew):
        secret = self.get_secret(params.get("credential_name", ""))
        state = self.load_checkpoint(checkpoint_dir, stanza)
        logger.info("start input=%s since=%s credential_present=%s", stanza, state.get("since"), bool(secret))

        # TODO: call the API here. Verify TLS, set a timeout, page through results,
        # and stop on HTTP errors. `records` is a placeholder.
        records = [{"id": "example-1", "message": "replace me", "time": time.time()}]

        newest = state.get("since")
        for record in records:
            ew.write_event(Event(
                data=json.dumps(record, separators=(",", ":")),
                stanza=stanza,
                time=record.get("time"),
                sourcetype=params.get("sourcetype") or "@@SOURCETYPE@@",
            ))
            newest = record.get("time", newest)
        # Save progress only after the events were written.
        self.save_checkpoint(checkpoint_dir, stanza, {"since": newest})
        logger.info("done input=%s events=%d", stanza, len(records))

    def get_secret(self, name):
        """Read a secret from storage/passwords in this app's namespace.

        self.service is not scoped to an app, and an unscoped service does not
        see app-scoped credentials, so build a scoped one from the same token.
        """
        scoped = client.Service(token=self.service.token, host=self.service.host, port=self.service.port,
                                scheme=self.service.scheme, owner="nobody", app=APP_ID)
        for credential in scoped.storage_passwords:
            if credential.realm == APP_ID and credential.username == name:
                return credential.clear_password
        raise ValueError(f"credential '{name}' (realm {APP_ID}) is not stored; configure the app first")

    @staticmethod
    def checkpoint_path(checkpoint_dir, stanza):
        return os.path.join(checkpoint_dir, hashlib.sha256(stanza.encode("utf-8")).hexdigest() + ".json")

    def load_checkpoint(self, checkpoint_dir, stanza):
        try:
            with open(self.checkpoint_path(checkpoint_dir, stanza), encoding="utf-8") as handle:
                return json.load(handle)
        except (OSError, ValueError):
            return {}

    def save_checkpoint(self, checkpoint_dir, stanza, state):
        path = self.checkpoint_path(checkpoint_dir, stanza)
        temporary = path + ".tmp"
        with open(temporary, "w", encoding="utf-8") as handle:
            json.dump(state, handle)
        os.replace(temporary, path)     # atomic: a crash never leaves a half-written checkpoint


if __name__ == "__main__":
    sys.exit(Input().run(sys.argv))
'''

INPUTS_SPEC = """
[@@SCHEME@@://<name>]
base_url = <string>
* Base URL of the API. Must start with https://
credential_name = <string>
* Name of the secret stored through the app's setup page (realm @@APP_ID@@).
* The secret itself is never written to this file.
"""

INPUTS_CONF = """
# Scheme-level defaults. AppInspect reads python.version/python.required here.
[@@SCHEME@@]
python.version = python3
python.required = @@PYTHON@@
sourcetype = @@SOURCETYPE@@
interval = 300
disabled = 1
"""

PROPS_CONF = """
# Index-time parsing for the events this app collects. Lives on the first full
# Splunk instance that sees the data (heavy forwarder or indexer).
[@@SOURCETYPE@@]
SHOULD_LINEMERGE = false
LINE_BREAKER = ([\\r\\n]+)
TRUNCATE = 10000
TIME_PREFIX = "time"\\s*:\\s*
TIME_FORMAT = %s.%N
MAX_TIMESTAMP_LOOKAHEAD = 20
EVENT_BREAKER_ENABLE = true
EVENT_BREAKER = ([\\r\\n]+)
# Search-time: JSON fields are extracted when searching, not at index time.
KV_MODE = json
"""

COMMAND_PY = '''
"""Custom search command @@COMMAND@@ (streaming).

Search results are untrusted input: never pass a field value to a shell, a file
path, eval() or an unparameterised query.
"""
@@BOOTSTRAP@@
from splunklib.searchcommands import Configuration, Option, StreamingCommand, dispatch, validators  # noqa: E402


@Configuration()
class @@CLASS@@Command(StreamingCommand):
    """Adds <field>_length to every result.

    | makeresults | eval user="alice" | @@COMMAND@@ field=user
    """

    field = Option(require=True, validate=validators.Fieldname())

    def stream(self, records):
        for record in records:
            value = record.get(self.field, "")
            self.add_field(record, f"{self.field}_length", len(str(value)))
            yield record


dispatch(@@CLASS@@Command, sys.argv, sys.stdin, sys.stdout, __name__)
'''

COMMANDS_CONF = """
[@@COMMAND@@]
filename = @@COMMAND@@.py
chunked = true
python.version = python3
python.required = @@PYTHON@@
# Set is_risky = true if the command writes data, calls out or runs code:
# Splunk then asks for confirmation when it is launched from a link or dashboard.
is_risky = false
"""

SEARCHBNF_CONF = """
[@@COMMAND@@-command]
syntax = @@COMMAND@@ field=<field>
shortdesc = Adds <field>_length to each result.
description = Adds a field holding the length of the named field's value.
usage = public
example1 = ... | @@COMMAND@@ field=user
comment1 = Adds user_length to every result.
tags = @@APP_ID@@
"""

REST_PY = '''
"""REST endpoint @@ENDPOINT@@ (persistent handler).

Reachable on the management port as /services/@@APP_ID@@/@@NAME@@ and, through
web.conf [expose:...], from Splunk Web. Access is limited by the capability
named in restmap.conf; without one, every authenticated user could call it.
"""
@@BOOTSTRAP@@
import json

from splunk.persistconn.application import PersistentServerConnectionApplication  # ships with Splunk

from @@APP_ID@@_logging import get_logger  # noqa: E402

logger = get_logger("@@ENDPOINT@@")


class Handler(PersistentServerConnectionApplication):
    def __init__(self, command_line, command_arg):
        super().__init__()

    def handle(self, in_string):
        try:
            request = json.loads(in_string)
        except ValueError:
            return self.reply(400, {"error": "malformed request"})
        method = str(request.get("method", "")).upper()
        user = (request.get("session") or {}).get("user", "")
        # Log who did what; never log the session token, headers, cookies or the body.
        logger.info("request method=%s user=%s", method, user)
        if method == "GET":
            return self.reply(200, {"app": "@@APP_ID@@", "status": "ok"})
        return self.reply(405, {"error": "method not allowed"})

    @staticmethod
    def reply(status, body):
        return {"status": status, "payload": json.dumps(body),
                "headers": {"Content-Type": "application/json"}}
'''

RESTMAP_CONF = """
[script:@@ENDPOINT@@]
match = /@@APP_ID@@/@@NAME@@
script = @@ENDPOINT@@.py
scripttype = persist
handler = @@ENDPOINT@@.Handler
python.version = python3
python.required = @@PYTHON@@
requireAuthentication = true
capability = @@CAPABILITY@@
output_modes = json
passPayload = true
passSession = true
passSystemAuth = false
"""

WEB_CONF = """
# Lets Splunk Web (port 8000) proxy to the endpoint. List only the verbs the handler implements.
[expose:@@ENDPOINT@@]
pattern = @@APP_ID@@/@@NAME@@
methods = GET
"""

AUTHORIZE_CONF = """
# App-specific capability that gates the app's REST endpoint(s).
[capability::@@CAPABILITY@@]

# App-specific role. Never edit built-in roles (admin, power, user, sc_admin).
[role_@@APP_ID@@_admin]
@@CAPABILITY@@ = enabled
"""

ALERT_PY = '''
"""Custom alert action @@ACTION@@.

Splunk runs this script with --execute and writes a JSON payload to stdin.
"""
@@BOOTSTRAP@@
import json

from @@APP_ID@@_logging import get_logger  # noqa: E402

logger = get_logger("@@ACTION@@")


def run(payload):
    configuration = payload.get("configuration") or {}
    target = (configuration.get("target") or "").strip()
    if not target:
        logger.error("missing required parameter target search=%s", payload.get("search_name"))
        return 2
    # TODO: perform the action. Verify TLS, set a timeout, treat `result` as untrusted input.
    logger.info("alert action fired search=%s sid=%s", payload.get("search_name"), payload.get("sid"))
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] != "--execute":
        print("FATAL unsupported execution mode (expected --execute)", file=sys.stderr)
        sys.exit(1)
    try:
        sys.exit(run(json.loads(sys.stdin.read())))
    except Exception:
        logger.exception("alert action failed")
        sys.exit(3)
'''

ALERT_CONF = """
[@@ACTION@@]
is_custom = 1
label = @@LABEL@@: @@NAME@@
description = Sends the alert to @@LABEL@@.
icon_path = appIcon.png
payload_format = json
python.version = python3
python.required = @@PYTHON@@
param.target =
"""

ALERT_HTML = """
<form class="form-horizontal form-complex">
    <splunk-control-group label="Target" help="Where the alert is sent.">
        <splunk-text-input name="action.@@ACTION@@.param.target" id="@@ACTION@@_target"></splunk-text-input>
    </splunk-control-group>
</form>
"""

ALERT_SPEC = """
[@@ACTION@@]
param.target = <string>
* Where the alert is sent. Required.
"""

SAVEDSEARCHES_SPEC = """
action.@@ACTION@@ = [0|1]
* Enable the @@ACTION@@ alert action.
action.@@ACTION@@.param.target = <string>
* Where the alert is sent. Required.
"""

CUSTOM_CONF = """
# Settings for @@LABEL@@. Secrets do not belong here: store them with storage/passwords.
# log_level is an example and no generated code reads it yet: read it where the logger is
# created (get_logger takes a level), or replace it with the settings the app really has.
[general]
log_level = INFO
"""

CUSTOM_SPEC = """
[general]
log_level = <string>
* DEBUG, INFO, WARNING or ERROR.
* Default: INFO
"""

SERVER_CONF = """
# Replicate the app's own conf files between search head cluster members.
[shclustering]
@@REPLICATION@@
"""

COLLECTIONS_CONF = """
[@@COLLECTION@@]
field.key = string
field.value = string
field.updated = time
enforceTypes = false
replicate = false
"""

TRANSFORMS_CONF = """
[@@COLLECTION@@_lookup]
external_type = kvstore
collection = @@COLLECTION@@
fields_list = _key, key, value, updated
"""


# --------------------------------------------------------------------------- driver

def write(root: Path, rel: str, content, created: list[str], binary: bool = False) -> None:
    path = root / rel
    if path.exists():
        print(f"  keep   {rel} (already exists)")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    if binary:
        path.write_bytes(content)
    else:
        write_lf(path, content)
    created.append(rel)


def write_lf(path: Path, content: str) -> None:
    """Write text with LF line endings on every platform (Path.write_text has no newline= before 3.10)."""
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)


def append_conf(root: Path, rel: str, content: str, created: list[str]) -> None:
    """Add stanzas to a conf file the scaffold itself is building in this run."""
    path = root / rel
    if path.exists() and rel not in created:
        print(f"  keep   {rel} (already exists; add this yourself)\n{content}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    write_lf(path, (existing.rstrip("\n") + "\n\n" if existing else "") + content)
    if rel not in created:
        created.append(rel)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Create an AppInspect-clean Splunk app skeleton.")
    parser.add_argument("parent_dir", type=Path, help="directory in which the app folder is created")
    parser.add_argument("--id", required=True, help="app id = folder name, e.g. acme_widget")
    parser.add_argument("--label", required=True, help="display name, 5-80 characters")
    parser.add_argument("--author", default="CHANGE ME")
    parser.add_argument("--description", default="CHANGE ME: one sentence, at most 200 characters.")
    parser.add_argument("--python", default="3.13", help="python.required value, e.g. 3.13 or '3.9, 3.13'")
    parser.add_argument("--splunkbase", action="store_true", help="public app: leave check_for_updates on")
    parser.add_argument("--modinput", action="append", default=[], metavar="NAME")
    parser.add_argument("--command", action="append", default=[], metavar="NAME")
    parser.add_argument("--rest", action="append", default=[], metavar="NAME")
    parser.add_argument("--alert", action="append", default=[], metavar="NAME")
    parser.add_argument("--conf", action="append", default=[], metavar="NAME", help="custom conf file")
    parser.add_argument("--kvstore", action="append", default=[], metavar="NAME", help="KV Store collection")
    parser.add_argument("--force", action="store_true", help="add missing files to an existing app directory")
    args = parser.parse_args(argv[1:])

    app_id = args.id
    if not ID_RE.match(app_id):
        parser.error("--id: letters, digits, '_' or '-'; must not start with a digit; no dots")
    if not 5 <= len(args.label) <= 80:
        parser.error("--label must be 5 to 80 characters long")
    if len(args.description) > 200:
        parser.error("--description must be at most 200 characters")
    python_required = ", ".join(p.strip() for p in args.python.split(",") if p.strip())
    if not re.match(r"^3\.\d+(, 3\.\d+)*$", python_required):
        parser.error("--python: comma-separated versions such as 3.13 or 3.9,3.13")
    prefix = re.sub(r"[^a-z0-9]+", "_", app_id.lower()).strip("_")
    alnum_prefix = re.sub(r"[^a-z0-9]", "", app_id.lower())

    root = args.parent_dir / app_id
    if root.exists() and any(root.iterdir()) and not args.force:
        print(f"ERROR: {root} exists and is not empty (use --force to add missing files only)", file=sys.stderr)
        return 1
    created: list[str] = []
    values = {"APP_ID": app_id, "LABEL": args.label, "AUTHOR": args.author, "DESCRIPTION": args.description,
              "PYTHON": python_required, "CHECK_UPDATES": "true" if args.splunkbase else "false",
              "BOOTSTRAP": BOOTSTRAP.strip("\n"), "SOURCETYPE": f"{prefix.replace('_', ':')}:events"}
    custom_confs = [f"{prefix}_{re.sub(r'[^a-z0-9_]', '_', n.lower())}" if not n.lower().startswith(prefix) else n.lower()
                    for n in args.conf]
    triggers = ""
    if custom_confs:
        triggers = "\n[triggers]\n# Without a trigger, every change to a custom conf file makes Splunk ask for a restart.\n" + \
                   "".join(f"reload.{name} = simple\n" for name in custom_confs)
    meta_extra: list[str] = []
    needs_python = bool(args.modinput or args.command or args.rest or args.alert)

    write(root, "default/app.conf", render(APP_CONF, {**values, "TRIGGERS": triggers}), created)
    write(root, "README.md", render(README, values), created)
    write(root, "default/data/ui/nav/default.xml", render(NAV, values), created)
    write(root, f"default/data/ui/views/{app_id}_overview.xml", render(OVERVIEW, values), created)
    write(root, "default/macros.conf", render(MACROS, values), created)
    for name, size in (("appIcon.png", 36), ("appIcon_2x.png", 72), ("appIconAlt.png", 36), ("appIconAlt_2x.png", 72)):
        write(root, f"static/{name}", png(size, size), created, binary=True)
    if needs_python:
        write(root, f"bin/{app_id}_logging.py", render(LOGGING_HELPER, values), created)

    for raw in args.modinput:
        name = re.sub(r"[^a-z0-9_]", "_", raw.lower())
        scheme = name if name.startswith(prefix) else f"{prefix}_{name}"
        local = {**values, "SCHEME": scheme, "NAME": raw}
        write(root, f"bin/{scheme}.py", render(MODINPUT_PY, local), created)
        append_conf(root, "README/inputs.conf.spec", render(INPUTS_SPEC, local), created)
        append_conf(root, "default/inputs.conf", render(INPUTS_CONF, local), created)
        if not (root / "default/props.conf").exists():
            write(root, "default/props.conf", render(PROPS_CONF, local), created)

    for raw in args.command:
        name = re.sub(r"[^a-z0-9]", "", raw.lower())
        command = name if name.startswith(alnum_prefix) else f"{alnum_prefix}{name}"
        local = {**values, "COMMAND": command, "CLASS": command.capitalize()}
        write(root, f"bin/{command}.py", render(COMMAND_PY, local), created)
        append_conf(root, "default/commands.conf", render(COMMANDS_CONF, local), created)
        append_conf(root, "default/searchbnf.conf", render(SEARCHBNF_CONF, local), created)
        meta_extra.append(f"# Search commands are only usable from other apps when exported.\n[commands/{command}]\nexport = system\n\n"
                          f"[searchbnf/{command}-command]\nexport = system")

    capability = f"{prefix}_access"
    for raw in args.rest:
        name = re.sub(r"[^a-z0-9_]", "_", raw.lower())
        endpoint = f"{prefix}_rest_{name}"
        local = {**values, "ENDPOINT": endpoint, "NAME": name, "CAPABILITY": capability}
        write(root, f"bin/{endpoint}.py", render(REST_PY, local), created)
        append_conf(root, "default/restmap.conf", render(RESTMAP_CONF, local), created)
        append_conf(root, "default/web.conf", render(WEB_CONF, local), created)
        if not (root / "default/authorize.conf").exists():
            write(root, "default/authorize.conf", render(AUTHORIZE_CONF, local), created)

    for raw in args.alert:
        name = re.sub(r"[^a-z0-9_]", "_", raw.lower())
        action = name if name.startswith(prefix) else f"{prefix}_{name}"
        local = {**values, "ACTION": action, "NAME": raw}
        write(root, f"bin/{action}.py", render(ALERT_PY, local), created)
        append_conf(root, "default/alert_actions.conf", render(ALERT_CONF, local), created)
        write(root, f"default/data/ui/alerts/{action}.html", render(ALERT_HTML, local), created)
        append_conf(root, "README/alert_actions.conf.spec", render(ALERT_SPEC, local), created)
        append_conf(root, "README/savedsearches.conf.spec", render(SAVEDSEARCHES_SPEC, local), created)
        write(root, "appserver/static/appIcon.png", png(48, 48), created, binary=True)
        meta_extra.append(f"# Lets alerts in other apps use this action.\n[alert_actions/{action}]\nexport = system")

    for name in custom_confs:
        local = {**values, "CONF": name}
        write(root, f"default/{name}.conf", render(CUSTOM_CONF, local), created)
        write(root, f"README/{name}.conf.spec", render(CUSTOM_SPEC, local), created)
    if custom_confs:
        replication = "\n".join(f"conf_replication_include.{name} = true" for name in custom_confs)
        write(root, "default/server.conf", render(SERVER_CONF, {"REPLICATION": replication}), created)

    for raw in args.kvstore:
        name = re.sub(r"[^a-z0-9_]", "_", raw.lower())
        collection = name if name.startswith(prefix) else f"{prefix}_{name}"
        local = {**values, "COLLECTION": collection}
        append_conf(root, "default/collections.conf", render(COLLECTIONS_CONF, local), created)
        append_conf(root, "default/transforms.conf", render(TRANSFORMS_CONF, local), created)
        meta_extra.append(f"# KV Store data: readable by users of the app, writable by its admins only.\n"
                          f"[collections/{collection}]\naccess = read : [ * ], write : [ admin, sc_admin ]")

    extra = ("\n" + "\n\n".join(meta_extra) + "\n") if meta_extra else ""
    write(root, "metadata/default.meta", render(DEFAULT_META, {"META_EXTRA": extra}), created)

    print(f"created {len(created)} files in {root}")
    for rel in sorted(created):
        print(f"  new    {rel}")
    here = Path(__file__).resolve().parent
    print("\nnext steps")
    if needs_python:
        sdk = "splunk-sdk" if python_required == "3.13" or "3.9" not in python_required else '"splunk-sdk<3"'
        print(f"  1. vendor dependencies:  python3 -m pip install --target {root / 'bin' / 'lib'} {sdk}")
        print("     (splunk-sdk 3.x needs Python >= 3.13; pin splunk-sdk<3 when python.required lists 3.9)")
    print(f"  2. lint:                 python3 {here / 'lint_app.py'} {root}")
    print(f"  3. package:              python3 {here / 'package_app.py'} {root} -o dist")
    print("  4. validate:             splunk-appinspect inspect dist/<package>.tgz --mode precert --included-tags cloud")
    print("  5. replace the placeholder icons in static/ and every TODO / CHANGE ME")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

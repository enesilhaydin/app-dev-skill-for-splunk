# Python runtime: interpreter selection, SDK choice, vendoring, logging

Load this before writing or reviewing any Python that Splunk runs (modular and scripted inputs, search commands, REST handlers, alert actions, external lookups). It covers which interpreter runs the code, how to declare it, which SDK version fits, how dependencies get into the app, and how to log.

## Contents
1. Which Python runs your code
2. Declaring compatibility (`python.required` and `python.version`)
3. Choosing the SDK version
4. Vendoring dependencies
5. Rules for script code
6. Logging
7. Running a script by hand
8. Silent failures and gotchas
9. Sources

## 1. Which Python runs your code

Splunk never uses the system Python or your virtualenv. It runs scripts with an interpreter it ships under `$SPLUNK_HOME/bin`, and newer releases ship more than one. Always confirm on the target instead of assuming:

```bash
$SPLUNK_HOME/bin/splunk version
ls $SPLUNK_HOME/bin/python3*            # every bundled interpreter
```

| Platform release | What is documented | Source |
|---|---|---|
| Enterprise 9.2 | `python.version = python3` means Python 3.7 | [src: pycompat] |
| Enterprise 9.3 / 9.4 | Not stated on the documentation pages read. A post by Splunk's developer advisory team says that Splunk Enterprise 9.4 and later use Python 3.9 as the default interpreter; nothing was found for 9.3. `python.required` is ignored; read the interpreter on the instance (`ls $SPLUNK_HOME/bin/python3*`, `splunk cmd python3 --version`). Write for Python 3.9, and avoid syntax newer than 3.7 if 9.3 must be supported | [src: py3-essentials] (a post, not documentation) |
| Enterprise 10.0 / 10.1 | `python.version = python3` means Python 3.9; `python.required` is ignored | [src: pycompat] |
| Enterprise / Cloud 10.2 to 10.6 | `python.required` is honoured. Python 3.9 stays the default for extension points, 3.13 is available by opt-in; Splunk Web itself runs on 3.13 only | [src: pycompat] [src: whatsnew-102] |
| Cloud 10.7 | 3.13 is the default, 3.14 is available; `python.required` is expected on every Python extension point | [src: pycompat] |

- **INFO** Maintained Enterprise lines on 2026-12-21 (Docker Hub tags): 9.4, 10.0, 10.2, 10.4, 10.6. Splunk Cloud runs ahead of Enterprise. Treat any "latest version" statement, including this one, as stale until checked. [src: dockerhub]
- **INFO** When `python.required` is present, Splunk reads the comma-separated list, drops versions the installation does not have, and runs the highest that remains. If none is available it falls back to the default interpreter. [src: pycompat]
- **MUST** Code that runs inside Splunk Web (legacy CherryPy controllers, Mako templates) always gets the newest bundled interpreter, whatever the conf says. Another reason not to build those. [src: pycompat]
- **INFO** If neither key is set, the script silently runs on whatever `server.conf [general] python.version` resolves to (Python 3.9 was observed on a 10.4 instance that also bundles 3.13). There is no global `python.required`. [src: upstream-app-builder] [src: pycompat]

## 2. Declaring compatibility

- **MUST** Set `python.required` on every Python extension point, listing every version you actually tested. AppInspect 4.4.0 turned the `check_*_python_required` checks into failures, so an app without it no longer passes Cloud vetting. [src: ai-whatsnew]
- **MUST** Keep `python.version = python3` next to it. Splunk 10.1 and older ignore `python.required`, and AppInspect still runs the older `python.version` checks (`check_command_scripts_python_version`, `check_inputs_conf_spec_stanzas_has_python_version_property`, `check_rest_handler_python_executable_exists`, `check_scripted_inputs_python_version`). On 10.2+ `python.required` wins when both are present. [src: pycompat-howto] [src: ai-catalog]
- **SHOULD** Prefer explicit versions over `latest`; the spec calls `latest` an internal value tied to a feature under development. [src: app-conf-spec]

| Extension point | File and stanza that carries both keys |
|---|---|
| Custom search command | `commands.conf` `[<command>]` |
| Modular input | `inputs.conf` scheme stanza `[<scheme>]`, and the same value on each `[<scheme>://<name>]` you ship. AppInspect reads `python.version` from the scheme stanza. |
| Scripted input | `inputs.conf` `[script://...]` |
| REST handler | `restmap.conf` `[script:<name>]` and `[admin_external:<name>]` |
| Alert action | `alert_actions.conf` `[<action>]` |
| External (scripted) lookup | `transforms.conf` stanza with `external_cmd` / `external_type = python` |
| Scripted auth, coldToFrozen script, credential verify script | `authentication.conf`, `indexes.conf`, `app.conf [credentials_settings]` |

```ini
# default/commands.conf: runs on 9.x/10.0/10.1 (python.version) and on 10.2+ (python.required)
[acmewidgetscore]
filename = acmewidgetscore.py
chunked = true
python.version = python3
python.required = 3.9, 3.13
```

- **INFO** For modular inputs Splunk picks the interpreter for introspection from the scheme stanza (else the highest value among enabled instances), and at run time from the instance stanza, then the scheme stanza, then `python.version`. One value on the scheme stanza keeps this predictable. [src: inputs-conf-spec]
- **INFO** Existing app with only `python.version`: `$SPLUNK_HOME/bin/update_python_required.py --app-root=<app> --preview --python.required=3.13`, then `--default --update`. It only touches stanzas that already have `python.version`. [src: pycompat-migrate]
- **MUST** Test on every version you list. Listing `3.9, 3.13` means the code and every vendored dependency must import and run on both. Splunk tells developers not to assume that an app works until it has been tested on the target Python versions. [src: pycompat-howto]

## 3. Choosing the SDK version

| Target | `python.required` | `splunk-sdk` (`splunklib`) | Why |
|---|---|---|---|
| 10.2+ only, or Cloud | `3.13` (add `3.14` once tested) | 3.x | 3.x needs Python >= 3.13 and brings `splunklib.ai` |
| Must also run on 9.x, 10.0, 10.1 (Python 3.7/3.9) | `3.9, 3.13` | 2.1.x | SDK 3.x fails to import on 3.9 |

- **INFO** Verified on 2026-12-21: `splunk-sdk` 3.0.2 declares `requires_python >= 3.13`. SDK 3.0.0 removed `ResultsReader` and the bundled `six`, added `splunklib.ai`, `service.patch`/`put`, and `self.service` inside `validate_input`. Use `JSONResultsReader`. [src: pypi] [src: sdk-releases]
- **MUST** Bundled SDK must be at least 2.0.2 or AppInspect fails `check_python_sdk_version`; an SDK older than the newest release is reported as a warning. [src: ai-source]
- **INFO** That warning ("Detected an outdated version of the Splunk SDK for Python ... Upgrade to 3.0.0 or later") is expected for an app that ships SDK 2.1.x because it must run on Python 3.9. Do not silence it by vendoring 3.x: the app would stop importing on 3.9. Record the reason instead. The same check prints "Directory does not contain Splunk SDK for Python" once for every other vendored package it looks at; that line is noise, not a finding. [src: ai-source] [src: skill-tests]
- **INFO** `import splunklib` is the SDK you vendor. `import splunk` (for example `splunk.persistconn`, `splunk.rest`, `splunk.admin`) is Splunk's own internal package: it exists only inside a Splunk install, is not on PyPI and has no public API reference. [src: sdk-readme]
- **MUST NOT** Edit files under `splunklib/`. Splunk does not support a modified SDK, and AppInspect matches vendored SDK files against a trusted-library list. [src: sdk-readme] [src: ai-cliref]

## 4. Vendoring dependencies

Splunk puts the script's own directory on `sys.path` and nothing else. Whatever is importable in your development environment is irrelevant at run time.

```bash
# from the app root; pure-Python packages
python3 -m pip install --target bin/lib "splunk-sdk<3" requests      # or: uv pip install --target bin/lib ...
find bin/lib -name '__pycache__' -prune -exec rm -rf {} +
rm -f bin/lib/.lock                                                   # uv leaves it behind; hidden files fail packaging
```

```python
# first lines of every script in bin/
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))

from splunklib import client  # noqa: E402  (after the path fix on purpose)
```

- **MUST** Vendor everything you import that is not in the standard library, `splunklib` included: Splunk's Python does not ship it. A missing package shows up only at run time as `ModuleNotFoundError` in `splunkd.log`, and the input or command simply never appears. `scripts/lint_app.py` reports it as EXT075. [src: upstream-app-builder] [src: sdk-readme]
- **MUST** Wheels with native code must match the target, not your laptop: Splunk Cloud is Linux x86_64 only, Enterprise may also be aarch64 or Windows. Fetch them explicitly, for example `pip install --target bin/lib --platform manylinux2014_x86_64 --python-version 3.13 --only-binary=:all: <pkg>`. A macOS `.so` inside the package fails at import on the server and can trip AppInspect's binary checks. Prefer pure-Python dependencies. [src: sdk-readme] [src: cloudready]
- **MUST** Keep binaries out of the indexer tier unless they are aarch64-compatible (`check_idx_binary_compatibility`), and ship only binaries whose origin you can show: Splunkbase requires binary content to be what it claims to be. [src: splunkbase-std] [src: ai-catalog]
- **SHOULD** Keep the source or a reproducible build recipe for anything compiled; reviewers ask for it, and it is the only way to patch a vulnerability in it later.
- **SHOULD** Record what you vendored and at which version (a `requirements.txt` at the repository root, outside or inside the app) and re-check it for known vulnerabilities at every release. See [security.md](security.md) section 9.
- **SHOULD** Do not rely on packages that happen to ship with Splunk's Python (`requests`, `urllib3`, `yaml` and others). Their versions change between releases and are not a contract.
- **INFO** UCC add-ons use `lib/` at the app root and `import import_declare_test` instead of the bootstrap above; see [ucc-framework.md](ucc-framework.md).

## 5. Rules for script code

- **MUST** Name scripts uniquely, prefixed with the app id (`acme_widget_events.py`). Never name a file in `bin/` after a standard-library module: `check_prohibited_python_filenames` fails on `builtins.py`, `copyreg.py`, `html.py`, `http.py`, `queue.py`, `reprlib.py`, `socketserver.py`, `test.py`, `tkinter.py`, `winreg.py`, `xmlrpc.py`, `_thread.py`, `_dummy_thread.py`, `_markupbase.py`, because the file would be imported in place of the real module. [src: ai-source] [src: anatomy]
- **MUST** Do not depend on a `#!` line to pick the interpreter, and never unset `LD_LIBRARY_PATH`: Splunk Cloud starts every script with its own interpreter and that variable is how the interpreter finds Splunk's libraries. [src: cloudvetting]
- **MUST** No custom or bundled Python interpreter, no `.pyc`/`.pyo`, no debugger or profiler imports in shipped code (`check_for_custom_python_interpreters`, `check_for_compiled_python`, `check_for_debugging_and_profiling`). [src: ai-catalog]
- **MUST** Never hard-code `/opt/splunk` or any absolute path. Build paths from `os.environ["SPLUNK_HOME"]` and the script's own location; `$SPLUNK_HOME` is read-only for apps on Cloud and must not be modified. [src: cloudvetting] [src: cloudready]
- **MUST** Exit cleanly: release files, sockets and child processes on every path (`with`, `try/finally`). Splunk's own example of a resource-leak denial of service is an `open()` without a guaranteed `close()`. [src: sec-bp]
- **SHOULD** Keep concurrency small and justified. AppInspect flags thread and process use (`check_for_possible_threading`); Splunk's guidance is fewer than 25 threads and never touching processes you did not start. [src: ai-guide]
- **SHOULD** Use exit code 0 for success and non-zero for failure; give every network call a timeout; validate every parameter before use ([security.md](security.md) section 4).
- **SHOULD** Write for 64-bit Linux first (required on Cloud). If Windows matters, avoid shell scripts, use `os.path.join`, and keep paths short: Windows caps a path at 260 characters. [src: cloudvetting] [src: csc-security]

## 6. Logging

- **MUST** Never log secrets, session keys, authorization headers, raw request or alert payloads, or personal data. Logs are indexed into `_internal`, end up in diagnostic bundles, and several Splunk-built add-ons earned advisories for exactly this. [src: cloudready] [src: logging-bp] [src: svd-2024-0111]
- **MUST** Write log files only to `$SPLUNK_HOME/var/log/splunk/<app_id>.log` or `$SPLUNK_HOME/var/log/splunk/<app_id>/<name>.log`. Those are the two places Splunk Cloud lets an app write logs, and Splunk indexes that directory into `_internal`. [src: cloudready]
- **SHOULD** Use the `logging` module with a rotating handler, one line per event, timestamp first, then level and `key=value` pairs (quote values with spaces). Include a stable identifier such as the input stanza or search id so events can be correlated. [src: logging-bp] [src: logging-ext]
- **INFO** For modular inputs, anything written to stderr goes to `splunkd.log`; start the line with `DEBUG`, `INFO`, `WARN`, `ERROR` or `FATAL` (default `ERROR`). stdout is the event stream: a stray `print()` corrupts it. [src: mi-logging]

```python
import logging
import logging.handlers
import os
import sys

APP_ID = "acme_widget"

def get_logger(name, level=logging.INFO):
    logger = logging.getLogger(f"{APP_ID}.{name}")
    if logger.handlers:                      # already configured in this process
        return logger
    logger.setLevel(level)
    logger.propagate = False
    home = os.environ.get("SPLUNK_HOME")
    if home:
        path = os.path.join(home, "var", "log", "splunk", f"{APP_ID}.log")
        handler = logging.handlers.RotatingFileHandler(path, maxBytes=10_000_000, backupCount=5)
    else:                                    # run by hand outside Splunk
        handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter(
        "%(asctime)s %(levelname)s pid=%(process)d component=%(name)s %(message)s"))
    logger.addHandler(handler)
    return logger

log = get_logger("events")
log.info("poll finished input=%s events=%d credential_present=%s", stanza, count, bool(secret))
```

Find the output with `index=_internal source=*acme_widget.log`. Make the level configurable (a custom conf setting or the UCC logging tab) and keep DEBUG off by default.

## 7. Running a script by hand

Running a script outside Splunk shows the traceback Splunk would swallow.

```bash
# preferred: Splunk's wrapper sets the environment the interpreter needs
$SPLUNK_HOME/bin/splunk cmd python3 $SPLUNK_HOME/etc/apps/acme_widget/bin/acme_widget_events.py --scheme

# a specific bundled interpreter (the bare binary needs Splunk's library path)
LD_LIBRARY_PATH=$SPLUNK_HOME/lib $SPLUNK_HOME/bin/python3.13 bin/acme_widget_events.py --scheme
```

- **INFO** Without the library path the bundled binary fails with `error while loading shared libraries: libssl.so...`; Splunk sets it for child processes, a plain shell does not. [src: upstream-app-builder]
- **SHOULD** Lint and type-check with a virtualenv on the same Python minor version as the target (`ruff`, a type checker). That environment is for tooling only and never runs inside Splunk.

- **INFO** `bin/lib` or `lib/` at the app root: both work and both pass AppInspect 4.4.1 (the scaffold of this skill uses `bin/lib`, UCC builds into `lib/`). A post by Splunk's developer advisory team asks for external dependencies in `lib/`, "not /bin", and for no private copy of `six` or `future`. For a new hand-written app prefer `lib/` if nothing else decides it; do not move the libraries of a working app for this alone. [src: py3-essentials] [src: skill-tests]
- **INFO** Existing apps vendor in other places than `bin/lib`: `bin/vendor/`, `bin/packages/`, `bin/<app>/aob_py3/` (Add-on Builder). Any of them works as long as the directory is put on `sys.path` before the import. A copy made by hand often has no `.dist-info` directory; the SDK version is then only in `splunklib/__init__.py` (`__version_info__`), which is where AppInspect and `lint_app.py` read it.

## 8. Silent failures and gotchas

| Symptom | Cause | Fix |
|---|---|---|
| Input type or command never shows up, nothing in the UI | Import error at start-up (dependency not vendored, wrong Python) | Run by hand (section 7); read `splunkd.log`/`python.log`; vendor into `bin/lib` |
| Works on the developer's Splunk, fails on the customer's | Dependency came from the dev environment, or a platform-specific wheel was vendored | Section 4; test on a clean instance |
| `ImportError` for `splunklib` on Python 3.9 | SDK 3.x vendored for an app that lists 3.9 | Pin `splunk-sdk<3` or drop 3.9 |
| AppInspect fails `check_*_python_required` | Only `python.version` present | Add `python.required` |
| Works on 10.2+, breaks on 10.1 or older | Only `python.required` present | Add `python.version = python3` |
| Code runs on an unexpected Python | Neither key set, server default applies | Set both keys |
| Events contain debug text, or XML parse errors in `splunkd.log` | `print()` in a modular input | Log through `logging` or `EventWriter.log` |
| Hidden-file failure after vendoring | `bin/lib/.lock` from `uv`, `__pycache__` | Remove; `scripts/package_app.py` drops them |

## 9. Sources

| Tag | Source |
|---|---|
| pycompat | https://dev.splunk.com/enterprise/docs/developapps/python-compatibility |
| pycompat-howto | https://dev.splunk.com/enterprise/docs/developapps/python-compatibility/specify-python-compatibility |
| pycompat-migrate | https://dev.splunk.com/enterprise/docs/developapps/python-compatibility/update-python-configuration-migration-script |
| whatsnew-102 | Splunk Enterprise 10.2 "What's new" (Python 3.13 opt-in), via help.splunk.com release notes |
| app-conf-spec, inputs-conf-spec | https://help.splunk.com/en/splunk-enterprise/administer/admin-manual/10.4/configuration-file-reference/10.4.1-configuration-file-reference/ (`app.conf`, `inputs.conf`) |
| ai-whatsnew | https://dev.splunk.com/enterprise/docs/relnotes/relnotes-appinspectcli/whatsnew |
| ai-catalog | https://dev.splunk.com/enterprise/reference/appinspect/appinspectcheck (refresh with `scripts/appinspect_catalog.py`) |
| ai-cliref | https://dev.splunk.com/enterprise/reference/appinspect/appinspectcliref |
| ai-guide | https://dev.splunk.com/enterprise/docs/developapps/testvalidate/appinspect |
| ai-source | splunk-appinspect 4.4.1 source (PyPI wheel): `check_python_files.py`, `check_modular_inputs.py` |
| pypi | https://pypi.org/pypi/splunk-sdk/json (checked 2026-12-21) |
| skill-tests | AppInspect CLI 4.4.1 runs made while writing this skill (2026-12-21) on packages vendoring `splunk-sdk` 2.1.1 and 3.0.2 |
| sdk-releases, sdk-readme | https://github.com/splunk/splunk-sdk-python (releases 3.0.0 to 3.0.2, README on `develop`) |
| dockerhub | https://hub.docker.com/r/splunk/splunk/tags (checked 2026-12-21) |
| anatomy | https://dev.splunk.com/enterprise/docs/developapps/createapps/appanatomy |
| cloudready | https://dev.splunk.com/enterprise/docs/planapps/cloudready |
| cloudvetting | https://dev.splunk.com/enterprise/docs/releaseapps/cloudvetting |
| sec-bp | https://dev.splunk.com/enterprise/docs/developapps/testvalidate/securitybestpractices |
| csc-security | https://dev.splunk.com/enterprise/docs/devtools/customsearchcommands/securityresponsibilities |
| logging-bp | https://dev.splunk.com/enterprise/docs/developapps/addsupport/logging/loggingbestpractices |
| logging-ext | https://dev.splunk.com/enterprise/docs/developapps/addsupport/logging/loggingsplunkextensions |
| mi-logging | https://help.splunk.com/en/splunk-enterprise/developing-views-and-apps-for-splunk-web/10.4/modular-inputs/set-up-logging |
| splunkbase-std | https://dev.splunk.com/enterprise/docs/releaseapps/splunkbase/approvalcriteria |
| svd-2024-0111 | https://advisory.splunk.com/advisories/SVD-2024-0111 |
| upstream-app-builder | Splunk agent skills, `skills/splunk-app-builder` (Apache-2.0, commit 0b73ff9): behaviour Splunk's authors observed on live instances |
| py3-essentials | https://community.splunk.com/t5/Community-Blog/Future-Proof-Your-Splunk-Apps-Python-3-Essentials/ba-p/752183 (post by Splunk's developer advisory team, 2025-08-28; a post, not documentation) |

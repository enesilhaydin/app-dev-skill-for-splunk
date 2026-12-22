# Testing and CI

Load this when setting up tests for an app, validating a change, or wiring a pipeline. A Splunk app is tested in layers, cheapest first: each layer catches what the one before cannot see, and none of them replaces running the app on a real instance. Security tests have their own file: [security-testing.md](security-testing.md).

## Contents
1. Layers
2. Static checks
3. Unit tests without Splunk
4. A disposable Splunk instance
5. Functional checks on the instance
6. Knowledge-object and CIM tests: pytest-splunk-addon
7. Upgrade, distributed and UI tests
8. AppInspect: CLI, API, MCP
9. A CI pipeline
10. Definition of done
11. Sources

## 1. Layers

| Layer | Tool | Catches | Needs Splunk |
|---|---|---|---|
| Static | `scripts/lint_app.py`, linters, `splunk btool check` | Structure, conf mistakes, silent-failure patterns, security smells | No (btool: yes) |
| Unit | pytest on Python logic | Parsing, validation, pagination, error handling | No |
| Package | `scripts/package_app.py`, AppInspect CLI | Packaging standards, Cloud rules | No |
| Functional | Disposable instance | Whether inputs, commands, endpoints, dashboards actually work | Yes |
| Knowledge objects | pytest-splunk-addon | Field extractions, event types, tags, CIM compliance | Yes |
| Security | [security-testing.md](security-testing.md) | Authorization, injection, secrets | Yes |
| Release gate | AppInspect API, upgrade test | What Splunk will enforce; data and settings surviving an upgrade | Yes for the upgrade |

Splunk's Gold Standard names the same set: unit tests, automated knowledge-object tests, modular input tests, UI tests, `btool` validation, upgrade testing, portability across deployment types. [src: gold]

## 2. Static checks

```bash
python3 scripts/lint_app.py acme_widget                 # exit 1 on errors; --strict also on warnings; --json for tooling
python3 scripts/lint_app.py acme_widget --only sec      # security leads only
ruff check acme_widget/bin --exclude acme_widget/bin/lib
python3 -m compileall -q acme_widget/bin -x 'bin/lib'   # syntax on the Python version you target; delete __pycache__ afterwards
```

On an instance: `$SPLUNK_HOME/bin/splunk btool check` reports stanzas and keys that match no spec file, and `splunk btool <conf> list --app=<app> --debug` shows the merged result and where each value comes from. `btool` is unsupported and reads files on disk, but nothing else shows precedence as quickly. [src: btool] [src: gold]

`lint_app.py` exists because some defects pass every Splunk tool: see the list in [cloud-requirements.md](cloud-requirements.md) section 9.

The two conf checkers look at different things, so one does not replace the other. `btool check` validates stanza and setting names against the spec files and needs an instance. A syntax checker reads the file the way a strict parser would and catches what Splunk tolerates silently: a stanza header without its closing bracket (Splunk merges the settings into the previous stanza), a line without `=`, a duplicate stanza. `lint_app.py` does the syntax part (CONF001 and following). A team that wants it as a commit hook, together with sorted conf files and normalised dashboard XML for smaller diffs, can use the community tool `ksconf` (`ksconf check`, `ksconf sort`, `ksconf xml-format`, and `ksconf minimize` to reduce a `local/` file copied from `default/` to the real changes); it is not a Splunk product and not required by anything in this skill. [src: ksconf]

## 3. Unit tests without Splunk

Keep logic out of the Splunk entry points so it can be tested as plain Python: the `stream_events`, `handle`, `stream` and `--execute` functions should parse their input, call a function that knows nothing about Splunk, and write the result.

```python
# tests/test_validation.py: run with pytest, from the repository root
import io, json, sys
from pathlib import Path

BIN = Path(__file__).resolve().parents[1] / "acme_widget" / "bin"
sys.path[:0] = [str(BIN), str(BIN / "lib")]

import acme_widget_notify as action           # the alert action script


def test_rejects_non_https_target():
    assert action.run({"configuration": {"target": "http://example.com"}}) != 0


def test_execute_reads_stdin(monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"configuration": {"target": ""}})))
    assert action.run(json.loads(sys.stdin.read())) != 0
```

- **SHOULD** Test with the Python version Splunk will use (`python.required`), on every version listed.
- **INFO** `splunklib` is importable from `bin/lib`. The internal `splunk` package (`splunk.persistconn`, `splunk.rest`, `splunk.admin`) exists only inside Splunk: for REST handlers, inject a stub module into `sys.modules` before importing the handler, or keep the handler class a thin shell over tested functions.
- **SHOULD** Cover the unhappy paths that matter in production: timeouts, HTTP errors, malformed responses, empty pages, expired credentials, a missing or corrupt checkpoint, and values containing quotes, newlines, `..`, `;` and markup.
- **MUST NOT** Use real credentials or real customer data in tests or fixtures.

## 4. A disposable Splunk instance

```bash
# the password must satisfy Splunk's password policy; read it from the environment, never commit it
docker run -d --name splunk-dev --platform linux/amd64 \
  -p 8000:8000 -p 8089:8089 \
  -e SPLUNK_START_ARGS=--accept-license \
  -e SPLUNK_GENERAL_TERMS=--accept-sgt-current-at-splunk-com \
  -e SPLUNK_PASSWORD="$SPLUNK_ADMIN_PASSWORD" \
  splunk/splunk:10.4

until [ "$(docker inspect -f '{{.State.Health.Status}}' splunk-dev)" = "healthy" ]; do sleep 10; done

docker cp dist/acme_widget-1.0.0.tgz splunk-dev:/tmp/
docker exec -u splunk splunk-dev /opt/splunk/bin/splunk install app /tmp/acme_widget-1.0.0.tgz -auth "admin:$SPLUNK_ADMIN_PASSWORD"
docker exec -u splunk splunk-dev /opt/splunk/bin/splunk restart
```

- **MUST** Images of Splunk 10 need both acceptance variables; without `SPLUNK_GENERAL_TERMS` the container does not start. Setting them accepts Splunk's licence and general terms on behalf of whoever runs the container, so that person decides, not the automation. [src: docker-splunk]
- **MUST** Pin the image tag to the Splunk version you target (`splunk/splunk:10.4`, `:10.2`, `:9.4`); `latest` moves. Test the oldest and the newest version the app claims to support. [src: docker-splunk] [src: dockerhub]
- **INFO** Other documented ways to load an app: `SPLUNK_APPS_URL` at start, or a derived image that copies the app into `/opt/splunk/etc/apps`. A universal forwarder image exists as `splunk/universalforwarder`. [src: docker-splunk] [src: ptsa]
- **SHOULD** Install the packaged archive, not the source tree: it proves that what you ship works, including vendored libraries and file modes.
- **MUST** Never test against a production instance, and never point tests at production data.

## 5. Functional checks on the instance

Automate these with the REST API (`splunklib.client` in pytest works well); each is one request and one assertion.

| Component | Check |
|---|---|
| App | `GET /services/apps/local/<app>`: present, enabled, right version; no errors for the app in `splunkd.log` since start |
| Modular input | Scheme listed in `/services/data/modular-inputs`; create an instance through `POST /services/data/inputs/<scheme>`; wait one interval; events present in the test index with the expected sourcetype, `_time` and fields; restart and confirm no duplicates and no gap |
| Search command | `| makeresults | <command> ...` returns the expected fields; a missing argument gives a clean error; works as a non-admin; works from another app if exported |
| REST endpoint | Expected status and body per method; 401 without credentials; 403 for a role without the capability; 400 for malformed input |
| Alert action | `| makeresults | sendalert <action> param.<x>=...` runs once; the receiving test server got the request; nothing sensitive in the logs |
| Setup page | Saving writes the conf and the credential, sets `configured`, and a second save updates both |
| Dashboards | Each view loads (`GET /servicesNS/nobody/<app>/data/ui/views/<view>`), every panel's search returns results on test data, the browser console is clean |
| Saved searches | Each one runs (`| savedsearch "<name>"`) within its time budget and returns sane results |
| Logs | `index=_internal source=*<app>*` shows no ERROR for the test run, and no secret used in the test appears anywhere in `_internal` |

Input-specific end-to-end tests for UCC add-ons can use Splunk's `addonfactory-ucc-test` framework; custom UI can be driven with `addon-factory-smartx-ui-test-library` or any browser automation. [src: gold]

## 6. Knowledge-object and CIM tests: pytest-splunk-addon

It reads the add-on's conf files and generates tests: every extraction, alias, calculated field, lookup, event type and tag must actually produce values on sample data; tagged events must carry the CIM fields their data model needs; index-time settings behave as declared. [src: ptsa]

```python
# tests/knowledge/test_addon.py
from pytest_splunk_addon.standard_lib.addon_basic import Basic

class Test_App(Basic):
    def empty_method(self):
        pass
```

```bash
pytest tests/knowledge --splunk-type=external --splunk-app=acme_widget \
  --splunk-data-generator=tests/knowledge --splunk-host=localhost --splunk-port=8089 \
  --splunk-user=admin --splunk-password="$SPLUNK_ADMIN_PASSWORD" --splunk-hec-token="$SPLUNK_HEC_TOKEN" \
  -m "splunk_searchtime_fields or splunk_searchtime_cim"
```

- **INFO** Markers: `splunk_searchtime_fields`, `splunk_searchtime_cim`, `splunk_indextime`, `splunk_requirements`. Samples come from `pytest-splunk-addon-data.conf` plus sample files; the plugin ingests them itself. `--splunk-type=docker` starts Splunk from a compose file instead. [src: ptsa]
- **INFO** Version on 2026-12-21: 8.0.0 on PyPI requires Python 3.13; a 7.x line is still released for older Python. Its documented compose example predates the Splunk 10 terms variable: add `SPLUNK_GENERAL_TERMS`. [src: pypi] [src: ptsa] [src: docker-splunk]

## 7. Upgrade, distributed and UI tests

- **MUST** Upgrade test before every release: install the previous version, configure it (settings, credentials, an input with a checkpoint, a local override, a modified lookup), install the new package, and confirm everything survived and the new version works. [deployment-topology.md](deployment-topology.md) section 6.
- **SHOULD** If the app claims search head cluster or distributed support, test it there at least once per major release: settings and credentials written on one member appear on the others, inputs do not run twice, streaming commands work when executed on indexers.
- **SHOULD** Test as a non-admin role, and on Cloud-like conditions: Linux x86_64, no shell access assumed, only HTTPS on 443 outbound, the Python version of the target.
- **SHOULD** Performance: run scheduled searches and dashboards against a realistic data volume and check run time and skipped searches (`index=_internal sourcetype=scheduler status=skipped`). Apps that degrade a stack can be rejected for Cloud. [src: cloudvetting]

## 8. AppInspect: CLI, API, MCP

```bash
pip install splunk-appinspect            # or: uv tool install splunk-appinspect ; needs libmagic (brew install libmagic / apt-get install libmagic1)
python3 -c "import importlib.metadata as m; print(m.version('splunk-appinspect'))"   # the CLI has no --version; record this in every report
splunk-appinspect inspect dist/acme_widget-1.0.0.tgz --mode precert --included-tags cloud
splunk-appinspect inspect dist/acme_widget-1.0.0.tgz --mode precert --included-tags private_victoria \
    --data-format junitxml --output-file appinspect.xml --max-messages all
splunk-appinspect inspect dist/acme_widget-1.0.0.tgz --mode precert --included-tags cloud --ci   # exit 101 failure, 104 future failure, 103 warning
splunk-appinspect list checks --included-tags future
```

| Destination | Tags to pass |
|---|---|
| Splunkbase (public) | `cloud` |
| Private app, Cloud Victoria | `private_victoria` |
| Private app, Cloud Classic | `private_classic` |
| Enterprise only | none required; run `cloud` anyway to keep the app portable |
| Upcoming enforcement | `future` |

[src: ai-guide] [src: ai-tags] [src: ai-cliref]

- **INFO** Result states: failure and error block; `future_failure` will block after the grace period; warnings are for the author to judge; `not_applicable` and `skipped` mean the feature is absent or could not be checked. Without `--ci` the exit code is 0 even when checks fail (1 only for packaging-standard failures, 2 for an exception, 3 when a check errored). [src: ai-guide] [src: ai-cliref]
- **MUST** Read a report that shows many skipped checks with suspicion: one packaging-standard failure makes the CLI skip everything else. [src: skill-tests]
- **INFO** The API runs more checks than the CLI, and is what Splunkbase and Cloud use. Flow: log in at `https://api.splunk.com/2.0/rest/login/splunk` with a splunk.com account to get a token, `POST https://appinspect.splunk.com/v1/app/validate` with the package and `included_tags`, poll `GET /v1/app/validate/status/<request_id>`, fetch `GET /v1/app/report/<request_id>`. For private apps add `?included_tags=private_victoria` (or `private_classic`) on the status and report calls. [src: ai-api] [src: acs-apps]
- **INFO** As an MCP server for an AI coding agent: command `uvx`, arguments `["splunk-appinspect[mcp]", "mcp-server"]`. It validates a directory or package and returns failures with next steps. Run it after a batch of changes, not after every edit. [src: ai-cli]
- **INFO** AppInspect is offered without support or SLA; when the service is down, the CLI is the fallback. [src: ai-guide]
- **INFO** What `lint_app.py` does not mirror, so that only AppInspect finds it: allowed transforms on pretrained sourcetypes, the path rules for batch inputs, `python.required` on scripted authentication and `coldToFrozenScript`, platform-specific and multimedia Python modules, the Java SDK and Add-on Builder version floors, static dependencies and `slim` validation, ITSI modules, SPL2 modules (for example the `@run_as_owner` annotation), and the malware scan of the API. Of the 260 checks in the catalogue of 2026-12-21, the linter covers the ones an author trips over most often, by its own rules and not by re-implementing AppInspect. [src: skill-tests]

## 9. A CI pipeline

```yaml
# .github/workflows/app.yml
name: app
on: [push, pull_request]
permissions:
  contents: read
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.13"
      - name: Static checks
        run: |
          python3 skill-scripts/lint_app.py acme_widget --strict
          pip install ruff pytest
          ruff check acme_widget/bin --exclude acme_widget/bin/lib
      - name: Unit tests
        run: pytest tests/unit -q
      - name: Package
        run: python3 skill-scripts/package_app.py acme_widget -o dist
      - name: AppInspect CLI
        run: |
          sudo apt-get update && sudo apt-get install -y libmagic1
          pip install splunk-appinspect
          splunk-appinspect inspect dist/*.tgz --mode precert --included-tags cloud --ci \
            --data-format junitxml --output-file appinspect.xml --max-messages all
      - uses: actions/upload-artifact@v4
        if: always()
        with:
          name: package-and-report
          path: |
            dist/*.tgz
            appinspect.xml
```

- **MUST** Copy the two scripts from this skill's `scripts/` directory into the repository (shown as `skill-scripts/`) or call them from wherever they are checked in; they need only the standard library.
- **MUST** Credentials for the AppInspect API, Splunkbase or ACS come from the CI secret store, are passed through the environment or a config read from stdin (`printf 'user = "%s:%s"\n' "$U" "$P" | curl -sS -K - <url>`), and are never echoed. Do not run API jobs for pull requests from forks.
- **SHOULD** Pin every third-party action to a version, and pin `splunk-appinspect` when reproducibility matters more than catching new checks early; run an unpinned job on a schedule to see new checks coming.
- **INFO** Splunk publishes `splunk/appinspect-cli-action` (current major v2; its README still shows old tags) and `splunk/appinspect-api-action` (last released in 2023). Either can replace the manual steps. [src: ai-actions]
- **SHOULD** Add an integration job that starts the container from section 4, installs `dist/*.tgz` and runs the functional tests; keep it separate so the fast job stays fast.

## 10. Definition of done

1. `lint_app.py` reports no errors, and every warning is either fixed or explained.
2. Unit tests pass on every Python version in `python.required`.
3. The package built by `package_app.py` passes AppInspect CLI with the destination's tag: no failures, no errors, no unexplained future failures; then the API report agrees.
4. Installed from the package on a clean instance of the oldest and newest supported Splunk version: every extension point works end to end with real data, as admin and as an ordinary user.
5. `btool check` is clean for the app; the app's log and `_internal` show no errors for the test run and none of the test secrets.
6. Upgrade from the previous release preserves settings, credentials, checkpoints and local changes.
7. Security review done ([security-testing.md](security-testing.md)).
8. README, version, build and release notes updated ([packaging-and-release.md](packaging-and-release.md)).

Passing AppInspect and a script answering `--scheme` are necessary and prove little: neither shows that data arrives correctly or that a dashboard displays anything true. [src: upstream-app-builder]

## 11. Sources

| Tag | Source |
|---|---|
| gold | https://dev.splunk.com/enterprise/docs/planapps/splunk-add-on-gold-standard/add-on-pillars |
| btool | https://help.splunk.com/en/splunk-enterprise/administer/troubleshoot/10.0/first-steps/use-btool-to-troubleshoot-configurations |
| docker-splunk | https://github.com/splunk/docker-splunk (README and docs) |
| dockerhub | https://hub.docker.com/r/splunk/splunk/tags (checked 2026-12-21) |
| ptsa | https://splunk.github.io/pytest-splunk-addon/ |
| pypi | https://pypi.org/pypi/pytest-splunk-addon/json , https://pypi.org/pypi/splunk-appinspect/json |
| ai-guide | https://dev.splunk.com/enterprise/docs/developapps/testvalidate/appinspect |
| ai-cli | https://dev.splunk.com/enterprise/docs/developapps/testvalidate/appinspect/useappinspectclitool |
| ai-cliref | https://dev.splunk.com/enterprise/reference/appinspect/appinspectcliref |
| ai-tags | https://dev.splunk.com/enterprise/reference/appinspect/appinspecttagreference |
| ai-api | https://dev.splunk.com/enterprise/docs/developapps/testvalidate/appinspect/useappinspectapi |
| ai-actions | https://github.com/splunk/appinspect-cli-action , https://github.com/splunk/appinspect-api-action |
| acs-apps | Admin Config Service manual, "Manage private apps in Splunk Cloud Platform" (help.splunk.com) |
| cloudvetting | https://dev.splunk.com/enterprise/docs/releaseapps/cloudvetting |
| upstream-app-builder | Splunk agent skills, `skills/splunk-app-builder/references/dev-loop.md` (Apache-2.0, commit 0b73ff9) |
| skill-tests | Test runs made while writing this skill (2026-12-21, AppInspect CLI 4.4.1) |
| ksconf | https://ksconf.readthedocs.io/en/devel/cmd_check.html and https://pypi.org/pypi/ksconf/json (community tool, Apache licence, 0.13.10 on 2026-12-22; not tried for this skill) |

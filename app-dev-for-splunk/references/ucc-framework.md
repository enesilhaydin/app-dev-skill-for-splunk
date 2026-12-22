# UCC framework (`ucc-gen`) and solnlib

Use this file when building a data-collection add-on (modular inputs, config UI, REST handlers, alert actions) with the Universal Configuration Console, or when reviewing a UCC-built add-on.
Related files: `inputs.md` (hand-written modular inputs), `alert-actions.md`, `rest-endpoints.md`, `setup-pages.md` (non-UCC setup UI), `data-onboarding.md` (props/CIM), `testing-and-ci.md`, `packaging-and-release.md`, `cloud-requirements.md`, `python-runtime.md`.

Versions checked 2026-12-21: splunk-add-on-ucc-framework 6.6.1 (Python >=3.9,<3.14), solnlib 8.2.2, splunktaucclib 8.2.0 [src: pypi-json].

## Contents
1. When to use UCC
2. Install and commands
3. Repository layout
4. globalConfig structure and a complete example
5. Generated versus hand-maintained
6. Input helper modules
7. Custom REST handlers, hooks, UI extensions
8. OAuth
9. Logging and proxy tabs
10. Alert actions through UCC
11. Dependencies, OS-dependent libraries, `additional_packaging.py`, `.uccignore`
12. OpenAPI output
13. solnlib essentials
14. Version rules
15. Silent failures and gotchas
16. Verify
17. Sources

## 1. When to use UCC

| Situation | Choice |
|---|---|
| Add-on pulls data from an external API/service, needs account/proxy/logging config UI, encrypted secrets, several modular inputs | UCC |
| Add-on is conf-only (props/transforms/eventtypes/tags, no inputs, no UI) | UCC supports ".conf-only" add-ons (only `app.conf` and `metadata/` generated), but a plain directory is enough [src: ucc-trouble] |
| Dashboards/knowledge objects only, or a bespoke React/Dashboard Studio app | Not UCC; see `dashboards-and-ui.md`, `knowledge-objects.md` |
| One tiny scripted input, no UI | Hand-written input (`inputs.md`); UCC adds a build step and ~25 generated files |
| Source of truth is an Add-on Builder export | `ucc-gen import-from-aob --addon-name <dir>` (experimental, not on Windows) [src: ucc-cmds] |

- **SHOULD** Choose UCC for any new data-collection add-on. Splunk's Gold Standard for add-ons names UCC as the standard framework and treats building with it as central to meeting that standard [src: gold]; see `data-onboarding.md` for the checklist.
- **INFO** solnlib and splunktaucclib are open source, and their READMEs state that Splunk does not treat them as supported software [src: lib-readmes].

## 2. Install and commands

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install splunk-add-on-ucc-framework     # needs Python 3.9+ and Git (version from Git tags) [src: ucc-quick]
ucc-gen init --addon-name acme_widget --addon-display-name "Acme Widget Add-on" --addon-input-name acme_widget_events
ucc-gen build --source acme_widget/package --ta-version 1.0.0
ucc-gen package --path output/acme_widget
```

`ucc-gen` without a subcommand currently equals `build`; "eventually" that will be deprecated, so always write `ucc-gen build` [src: ucc-cmds].

- **MUST** Run the build from an environment that has `pip`, on a Python that UCC supports (`>=3.9,<3.14` for 6.6.1). The build calls `pip` to install `lib/requirements.txt`; under `uvx` it stops with `No module named pip`. A plain virtualenv as above works. [src: skill-tests] [src: pypi-json]
- **INFO** There is no `ucc-gen --version`; the version is the first line of the build log (`ucc-gen version 6.6.1 is used`). [src: skill-tests]
- **INFO** The build rewrites the source `globalConfig.json` in place when it migrates it to a newer `schemaVersion`. Commit the file before building so the change is visible. [src: skill-tests]

| Command | Flags (exact) |
|---|---|
| `build` | `--source` (default `package`), `--config` (default: globalConfig in the parent of `--source`; `.json`/`.yaml`), `--ta-version`, `-o/--output` (default `./output`), `--python-binary-name` (default `python3`), `-v/--verbose`, `--pip-version`, `--pip-legacy-resolver`, `--pip-custom-flag`, `--build-custom-ui`, `--overwrite` |
| `init` (>=5.19.0) | `--addon-name` (req), `--addon-rest-root`, `--addon-display-name` (req), `--addon-input-name` (req), `--addon-version` (default 0.0.1), `--overwrite`, `--add-license` (`Apache License 2.0`, `MIT License`, `SPLUNK PRE-RELEASE SOFTWARE LICENSE AGREEMENT` only), `--include-author` |
| `package` (>=5.30.0) | `--path` (req, built dir with `app.manifest`), `-o/--output` |
| `validate` (>=5.68.0) | `--addon-path` (req), `--output-file`, `--log-level`, `--log-file`, `--max-messages` (number or `all`); runs `splunk-appinspect` from `PATH` (install separately, e.g. `pipx install splunk-appinspect`) |
| `publish` (>=5.68.0) | `--app-id`, `--package-path`, `--splunk-versions` ("9.1,9.2"), `--cim-versions` ("5.x,6.x"), `--username`, `--password` (all req), `--make-visible` |
| `import-from-aob` (>=5.24.0) | `--addon-name` |

- **MUST** Never pass `--make-visible` casually: once a package has been uploaded with that flag, it can be neither deleted nor updated. `publish` also cannot replace an already-uploaded version or edit `splunk_versions`/`cim_versions` [src: ucc-cmds]. Reason: a wrong release goes public permanently.
- **MUST** `--pip-custom-flag` replaces the defaults (`--no-compile --prefer-binary --ignore-installed`); re-add them if you still want them [src: ucc-cmds]. Reason: dropping `--no-compile` ships `.pyc` files, which Splunkbase forbids (`*.pyo`/`*.pyc` not allowed) [src: splunkbase-std].
- **MUST NOT** Put credentials on the command line in CI for `publish`; read them from secrets/env. The flags take plain values, so mask them in logs.
- **INFO** `ucc-gen package` mimics basic `slim package`; it honours neither a `.slimignore` file nor the manifest `dependencies` section [src: ucc-cmds]. If you need either, package with `slim` or `scripts/package_app.py` (`packaging-and-release.md`).

## 3. Repository layout

```text
acme_widget/                    # repo root
  globalConfig.json             # parent of package/ (default for --config)
  additional_packaging.py       # optional build hook (same level as package/)
  package/
    app.manifest                # shared by UCC and slim
    LICENSES/  README.txt
    bin/                        # your input/helper code; generated inputs/REST handlers land here at build
    default/                    # hand-written confs: props.conf, transforms.conf, eventtypes.conf, tags.conf, ...
    lib/
      requirements.txt          # pip requirements (nothing installed if absent)
      exclude.txt               # optional: packages to delete after install
    appserver/static/           # icon, custom JS in js/build/custom/
    metadata/                   # default.meta
  tests/
output/acme_widget/             # build result: this directory is what you package
```
[src: ucc-quick, ucc-reqs, ucc-addpkg, ucc-repo-tree]

- **MUST** Package `output/<addon>/`, never `package/`. The source tree has no `lib/` contents, generated confs, or UI [src: ucc-reqs, ucc-genfiles].
- **SHOULD** Keep `output/` out of Git; rebuild in CI.

## 4. globalConfig structure and a complete example

Top-level keys: `meta` (required), `pages` (`configuration`, `inputs`, `dashboard`), `alerts`, `customSearchCommand`, `options` (`restHandlers`) [src: ucc-schema].
`meta` required: `displayName`, `name`, `restRoot`, `version`. Others: `schemaVersion`, `hideUCCVersion`, `checkForUpdates`, `defaultView` (`inputs|configuration|dashboard|search`), `navColor`, `os-dependentLibraries`, `supported_themes`, `supportedPythonVersion` (Splunk 10.1+), `isVisible`, `showFooter` [src: ucc-meta].
`restRoot`: "alphanumeric and `-`" and builds the REST endpoint names; `name` is the app id and must equal the `[package] id` / folder name [src: ucc-meta].

Entity types: `text`, `textarea`, `singleSelect`, `multipleSelect`, `checkbox`, `checkboxGroup`, `checkboxTree`, `radio`, `date`, `file`, `helpLink`, `oauth`, `interval`, `index`, `custom` [src: ucc-components]. Every entity: `field`, `label`, `type`; optional `help`, `tooltip`, `defaultValue`, `options`, `required` (default false), `encrypted` (default false), `validators`, `modifyFieldsOnValue` [src: ucc-entity].
Validators: `string{minLength,maxLength}`, `regex{pattern}`, `number{range,isInteger}`, `url`, `email`, `ipv4`, `date`, `index_name`; all take `errorMsg` [src: ucc-valid, ucc-schema].

- **SHOULD** Give every entity a validator. A form without validators can be open to security risks and behave in unexpected ways. Use `"validators": []` only when validation happens downstream [src: ucc-valid]. Reason: UCC warns at build time; a bad value goes straight into a stanza and later into a URL or command.
- **MUST** Mark secrets `"encrypted": true` so they are stored through Splunk's credential store, not clear text in `<name>_account.conf` (Splunkbase: no plain-text credentials; AppInspect checks secrets handling) [src: ucc-entity, splunkbase-std].

Minimal complete example (account tab with encrypted API key, logging tab, one input). It passes the validator of UCC 6.6.1. `schemaVersion` is what that release writes; keep whatever `ucc-gen init` or the last build put there. [src: skill-tests]

```json
{
  "meta": {
    "name": "acme_widget",
    "restRoot": "acme_widget",
    "version": "1.0.0",
    "displayName": "Acme Widget Add-on",
    "schemaVersion": "0.0.10",
    "supportedPythonVersion": ["3.9", "3.13"],
    "checkForUpdates": false
  },
  "pages": {
    "configuration": {
      "title": "Configuration",
      "description": "Set up accounts and logging",
      "tabs": [
        {
          "name": "account",
          "title": "Account",
          "table": {
            "actions": ["edit", "delete", "clone"],
            "header": [{"label": "Name", "field": "name"}, {"label": "Endpoint", "field": "endpoint"}]
          },
          "entity": [
            {"type": "text", "field": "name", "label": "Account name", "required": true,
             "validators": [{"type": "regex", "pattern": "^[a-zA-Z]\\w*$",
                             "errorMsg": "Start with a letter; letters, digits, underscore only."}]},
            {"type": "text", "field": "endpoint", "label": "API endpoint", "required": true,
             "validators": [{"type": "url"}, {"type": "regex", "pattern": "^https://", "errorMsg": "HTTPS only"}]},
            {"type": "text", "field": "api_key", "label": "API key", "required": true, "encrypted": true,
             "validators": [{"type": "string", "minLength": 1, "maxLength": 512}]}
          ]
        },
        {"type": "loggingTab"}
      ]
    },
    "inputs": {
      "title": "Inputs",
      "services": [
        {
          "name": "acme_widget_events",
          "title": "Widget events",
          "inputHelperModule": "acme_widget_events_helper",
          "disableNewInput": true,
          "table": {"actions": ["edit", "delete", "clone"],
                    "header": [{"label": "Name", "field": "name"}, {"label": "Interval", "field": "interval"},
                               {"label": "Index", "field": "index"}, {"label": "Status", "field": "disabled"}]},
          "entity": [
            {"type": "text", "field": "name", "label": "Name", "required": true,
             "validators": [{"type": "regex", "pattern": "^[a-zA-Z]\\w*$", "errorMsg": "Letters, digits, underscore."}]},
            {"type": "interval", "field": "interval", "label": "Interval", "defaultValue": "300", "required": true},
            {"type": "index", "field": "index", "label": "Index", "defaultValue": "default", "required": true},
            {"type": "singleSelect", "field": "account", "label": "Account", "required": true,
             "options": {"referenceName": "account"}}
          ]
        }
      ]
    }
  }
}
```
[src: ucc-config, ucc-inputs, ucc-entity, ucc-table, ucc-components; `referenceName` is shown only as a section title in ucc-components (exact semantics unverified: check the generated UI)]

Traps in this file, each checked against the validator of UCC 6.6.1 [src: skill-tests]:
- **MUST** Choose one table layout for the Inputs page. Either every service carries its own `table` (as above, one tab per input type), or the page has a single `pages.inputs.table` for all services, which is what `ucc-gen init` generates. Both are valid alone; a config that has both is rejected.
- **MUST** Do not give an `index` entity `validators`: the build rejects it. `defaultValue` and `required` are accepted.
- **INFO** The rejection reads `globalConfig file is not valid. Error: {...} is not valid under any of the given schemas` and names no field. To find the field, validate the file yourself against the schema shipped with the installed UCC and print the nested errors:

```python
import json, jsonschema, splunk_add_on_ucc_framework as ucc
from pathlib import Path
schema = json.loads((Path(ucc.__file__).parent / "schema" / "schema.json").read_text())
for error in jsonschema.Draft7Validator(schema).iter_errors(json.load(open("globalConfig.json"))):
    for cause in sorted(error.context or [error], key=lambda e: -len(e.absolute_path))[:5]:
        print("/".join(map(str, cause.absolute_path)), "->", cause.message[:160])
```

- **INFO** Name the service with the app id as prefix, because the service name becomes the input scheme, which is global on the instance. The cost is cosmetic: UCC also prefixes its REST handler names with `restRoot`, so the handler is called `acme_widget_acme_widget_events`.

Rules from the config/inputs pages [src: ucc-config, ucc-inputs]:
- Tab/service keys: `name`, `title`, `entity` (required); `groups`, `table`, `style` (`page|dialog`, default `dialog`), `options` (saveValidator), `hook`, `warning`, `conf`, `restHandlerName` OR (`restHandlerModule` + `restHandlerClass`), `hideForPlatform` (`cloud|enterprise`), `formTitle`; services also `inputHelperModule`, `subTitle`, `disableNewInput`.
- `capabilities` on `configuration`/`inputs` is emitted into `restmap.conf`; example `{"put": "admin_all_objects", "post": "list_storage_passwords"}`. Choose the least capability that works.
- **SHOULD** Set `disableNewInput: true` on inputs that cost money, hit rate-limited APIs, or must not run on every search head. New inputs then start disabled, and the generated scheme stanza in `default/inputs.conf` carries `disabled = true` [src: ucc-inputs] [src: skill-tests].

## 5. Generated versus hand-maintained

Generated into `output/<addon>/` [src: ucc-genfiles, ucc-dotconf]:
- `default/`: `app.conf` (merged from your `default/app.conf` plus `app.manifest`; adds `triggers`), `inputs.conf` (+ `README/inputs.conf.spec`; each stanza gets `python.version = python3`), `server.conf` (`shclustering`), `restmap.conf`, `web.conf`, `alert_actions.conf`, `eventtypes.conf`/`tags.conf` (adaptive response), `commands.conf`/`searchbnf.conf`, UI XML (`data/ui/views/*.xml`, `nav/default.xml`).
- `README/<name>_account.conf.spec`, `README/<name>_settings.conf.spec`.
- `bin/` REST handlers and modular-input scripts; `appserver/static/openapi.json`; `lib/`; `metadata/`; `globalConfig.json` into the source dir only when absent.

Hand-maintained: everything in `package/` (props, transforms, eventtypes, tags, savedsearches, lookups, macros, `default.meta`, README, LICENSES, icon, input helper modules, custom handlers, JS).

- **MUST** A `.conf` you place in `package/default/` is copied to the output instead of being generated, except `app.conf`, which is merged [src: ucc-dotconf]. Reason: a hand-written `inputs.conf` or `restmap.conf` silently replaces UCC's, so the UI and the stanzas drift apart. Do not add those; change globalConfig.
- **MUST** Do not edit `output/`. Anything not reproducible from `package/` + globalConfig is lost on the next build.
- **INFO** `ucc-gen build -v` labels files `created`, `copied`, `modified`, `conflict`; investigate every `conflict`, because such a file can stop the add-on from working when it is used incorrectly [src: ucc-cmds]. One is expected: `default/app.conf` is listed as `conflict` whenever you supply one, because it is merged [src: skill-tests].
- **MUST** Python extension points need `python.version = python3` and `python.required = <tested versions>` (`python-runtime.md`). UCC writes `python.version` by itself and writes `python.required` only when `meta.supportedPythonVersion` is set: `["3.9", "3.13"]` produces `python.required = 3.9, 3.13` in the generated `inputs.conf` and `restmap.conf`. Without it AppInspect fails the add-on (`check_modular_inputs_python_required`, `check_admin_external_restmap_conf_python_required`) [src: ucc-meta, appinspect-notes, skill-tests].
- **MUST** `package/default/app.conf` needs a `[launcher]` stanza. Without it UCC 6.6.1 stops with `KeyError: 'launcher'`, leaves a partial `output/` directory and still exits with code 0, so a CI job that only checks the exit code packages a broken add-on. Check that `output/<addon>/app.manifest` and `metadata/` exist after the build [src: skill-tests].
- **INFO** Where UCC generates an `app.conf` key itself, its value wins over yours. Set such values in globalConfig: `meta.checkForUpdates: false` gives `[package] check_for_updates = false` [src: skill-tests].

## 6. Input helper modules

Generated input scripts in `bin/` are regenerated on every build; put logic in a helper module so rebuilds do not discard it [src: ucc-helper].

```json
{"name": "acme_widget_events", "inputHelperModule": "acme_widget_events_helper", "title": "Widget events", "entity": []}
```
```python
# package/bin/acme_widget_events_helper.py  (created once, never overwritten)
import import_declare_test  # noqa: F401  sets sys.path to ../lib
import logging
from solnlib import log
from splunklib import modularinput as smi

def validate_input(definition: smi.ValidationDefinition):
    # raise ValueError for bad parameters; message is shown in the UI
    ...

def stream_events(inputs: smi.InputDefinition, event_writer: smi.EventWriter):
    for input_name, input_item in inputs.inputs.items():
        logger = log.Logs().get_logger("acme_widget_" + input_name.split("://")[-1])
        ...
```
Method signatures must match; an optional leading `self` argument gives access to the input-script instance [src: ucc-helper]. `inputs.inputs` and the logger naming are from the SDK/solnlib conventions, not verified against a sample here.

- **MUST** Start every `bin/` script with `import import_declare_test` before other third-party imports; otherwise `ModuleNotFoundError` at run time because `lib/` is not on `sys.path` [src: ucc-trouble].
- **MUST** In the input class `get_scheme`, keep `use_single_instance = False`; otherwise Splunk runs the script once and ignores `interval` (search `index=_internal ExecProcessor "interval: run once"`) [src: ucc-trouble].
- **SHOULD** Delete the checkpoint when an input is deleted (see section 7) or a re-created input with the same name reuses stale state [src: ucc-rest].

## 7. Custom REST handlers, hooks, UI extensions

REST handler for an input or config tab [src: ucc-rest]:
```json
{"name": "acme_widget_events", "restHandlerModule": "acme_widget_rh_inputs", "restHandlerClass": "WidgetInputHandler", "entity": []}
```
```python
# package/bin/acme_widget_rh_inputs.py
import import_declare_test
from splunktaucclib.rest_handler.admin_external import AdminExternalHandler

class WidgetInputHandler(AdminExternalHandler):
    def __init__(self, *args, **kwargs):
        AdminExternalHandler.__init__(self, *args, **kwargs)
    def handleRemove(self, confInfo):
        # delete checkpoint for self.callerArgs.id here (see solnlib checkpointer)
        AdminExternalHandler.handleRemove(self, confInfo)
```
- **MUST** Use `restHandlerModule`+`restHandlerClass` together; never combine with `restHandlerName` [src: ucc-config]. Native support: inputs since UCC 5.18.0, config pages since 5.41.0 [src: ucc-rest].
- **MUST** Validation failures raise `splunktaucclib.rest_handler.error.RestError`; call the parent handler last so the write happens only after validation passes [src: ucc-rest].
- **INFO** Generated handlers call `util.remove_http_proxy_env_vars()`, build `RestModel`/`DataInputModel`/`SingleModel` from `field.RestField(name, required, encrypted, default, validator)` and end with `admin_external.handle(endpoint, handler=...)` [src: ucc-rest].
- Standalone endpoints: top-level `options.restHandlers[]` with `name`, `endpoint`, `handlerType` (`EAI`), `registerHandler{file, actions}`; see `rest-endpoints.md` [src: ucc-schema].
- **Hooks** (JS): `"hook": {"src": "input_hook", "type": "external"}` on a tab or service; class methods `onCreate`, `onChange`, `onRender`, `onSave`, `onSaveSuccess`, `onSaveFail`, `onEditLoad`. `type: external` means ES-module syntax and no webpack. Put JS in `appserver/static/js/build/custom/` [src: ucc-hook]. UCC 6 removed AMD `require` for custom components and the custom menu component [src: ucc-whatsnew].
- **SHOULD** Prefer `validators` + a Python REST handler over JS for anything security-relevant; client-side checks are bypassable via the REST endpoint (`security.md`).

## 8. OAuth

Entity `{"type": "oauth", "field": "oauth", "label": "Auth", "options": {"auth_type": ["basic", "oauth"], "basic": [...], "oauth": [...]}}` [src: ucc-oauth].
- `auth_type` values: `basic`, `oauth` (authorization code, interactive), `oauth_client_credentials` (non-interactive); extra custom methods need backend handler support.
- **MUST** `basic` requires fields `username` and `password`. `oauth` requires `client_id`, `client_secret`, `redirect_url`, and `endpoint` (or `endpoint_authorize` + `endpoint_token`). `oauth_client_credentials` requires `client_id_oauth_credentials`, `client_secret_oauth_credentials`, `endpoint_token_oauth_credentials` (optional `scope`) [src: ucc-oauth].
- **MUST** Also set `auth_code_endpoint` (path, e.g. `/services/oauth2/authorize`) and `access_token_endpoint` for the interactive flow [src: ucc-oauth].
- **MUST** Mark `client_secret` and `password` `"encrypted": true`.
- Options: `oauth_popup_width/height` (600), `oauth_timeout` (180 s), `oauth_state_enabled` (default false: enable it for CSRF protection, a SHOULD), `oauth_type_labels`, `auth_label`. UCC 6 removed `oauth_field` [src: ucc-oauth, ucc-whatsnew].
- INFO The build generates `<ta>_redirect.xml` for the callback view [src: ucc-genfiles].

## 9. Logging and proxy tabs

- `{"type": "loggingTab"}`: defaults `name=logging`, field `loglevel`, levels DEBUG/INFO/WARNING/ERROR/CRITICAL, default INFO [src: ucc-log].
- `{"type": "proxyTab"}`: minimal gives `proxy_enabled`, `proxy_url`, `proxy_port`; opt in to `proxy_type` (`http|socks4|socks5`), `proxy_username`, `proxy_password` (encrypted), `proxy_rdns` by setting `"proxy_type": true`, `"username": true`, `"password": true`, `"dns_resolution": true` on the tab [src: ucc-proxy].
- **SHOULD** Override the host validator if you accept FQDNs/IPs: the documented default regex `^[a-zA-Z]\w*$` rejects dots [src: ucc-proxy].
- **SHOULD** Read both back in the input: `conf_manager.get_log_level(...)` and `conf_manager.get_proxy_dict(...)` (section 13). Honour the proxy for every outbound call; Cloud also requires HTTPS only (`cloud-requirements.md`).

## 10. Alert actions through UCC

Top-level `alerts[]`: `name` (alphanumeric, becomes the Python file), `label`, `description`, `entity` (types `text`, `textarea`, `checkbox`, `singleSelect`, `radio`, `singleSelectSplunkSearch`), optional `iconFileName` (in `appserver/static/`, default `alerticon.png`), `customScript` (script in `bin/`), `adaptiveResponse` (`activeResponse` is deprecated). Entity `field` is exposed as `param.<field>` in `alert_actions.conf` [src: ucc-alerts]. Behaviour, payload and security rules: `alert-actions.md`.

## 11. Dependencies, OS-dependent libraries, `additional_packaging.py`, `.uccignore`

`package/lib/requirements.txt` (pip format) and optional `package/lib/exclude.txt` (names only, no versions/markers/URLs/extras; `#` comments) [src: ucc-reqs].
```text
# package/lib/requirements.txt: pinned, for an add-on that must also run on Python 3.9
splunktaucclib==8.2.0
solnlib==7.0.0
splunk-sdk==2.1.1
```
- **MUST** Exclusion runs after install: unless you also exclude them explicitly, the dependencies of an excluded package may remain [src: ucc-reqs].
- **MUST** Pin every version. The build installs the requirements with the build host's Python and platform, and `ucc-gen init` writes them unpinned. Two things then go wrong without any error: on a Python 3.13 build host, `splunk-sdk` resolves to 3.x, which cannot be imported on Python 3.9; and solnlib 8 depends on `grpcio>=1.74.0` and `opentelemetry-*`, so a build on macOS puts macOS binaries into a package meant for Linux. With the three pins above the package contains pure Python only. [src: solnlib-r8] [src: pypi-json] [src: skill-tests]
- **SHOULD** If the add-on needs solnlib 8 or another package with native code, build on Linux x86_64 or declare the wheels under `os-dependentLibraries` (below), and check the output for `.so`, `.dylib` and `.pyd` files before packaging.
- `urllib3>=2` fails where `ssl` is built on OpenSSL 1.0.2k; pin `urllib3<2` in that case [src: ucc-trouble]; check against the Python/OpenSSL of your target Splunk before applying.
- **MUST** Python wheels with native code must match the target OS/arch. Declare them in `meta["os-dependentLibraries"]`:
```json
"os-dependentLibraries": [
  {"name": "cryptography", "version": "41.0.5", "platform": "manylinux2014_x86_64",
   "python_version": "3.9", "os": "linux", "target": "3rdparty/linux"},
  {"name": "cryptography", "version": "41.0.5", "platform": "win_amd64",
   "python_version": "3.9", "os": "windows", "target": "3rdparty/windows"}
]
```
  Keys: `name`, `version`, `platform`, `python_version`, `os` (`windows|linux|darwin`), `target` (all required), `dependencies` (default false = `--no-deps`; then `name==version` must also be in requirements.txt), `ignore_requires_python`. Different Python versions of one library need different `target`s. The build writes `bin/import_declare_test.py` choosing `lib/3rdparty/...` by `sys.platform`; your own `package/bin/import_declare_test.py` replaces it [src: ucc-os]. Wheel pip command: `pip install --no-deps --platform manylinux_2_17_x86_64 --python-version 37 --target <dir> --only-binary=:all: grpcio==1.54.2` [src: ucc-os]. Cloud runs Linux x86_64 (`cloud-requirements.md`); Splunk Enterprise 10.x may add aarch64 (`aarch64_compatibility` tag, see `testing-and-ci.md`).
- `meta.dependencyProfiles` (opt-in complete dependency sets per OS/arch/Python) exists in the develop-branch schema but not in the docs page; do not use unless your installed UCC accepts it [src: ucc-schema].
- **`additional_packaging.py`** at repo root, optional functions `cleanup_output_files(output_path: str, ta_name: str)` (runs first) and `additional_packaging(ta_name)` [src: ucc-addpkg]:
```python
from os.path import sep
from os import remove
def cleanup_output_files(output_path: str, ta_name: str) -> None:
    for rel in (["bin", "template_modinput_layout.py"], ["default", "redundant.conf"]):
        try:
            remove(sep.join([output_path, ta_name] + rel))
        except FileNotFoundError:
            pass
```
- **MUST** Do not use `.uccignore`: removed in UCC 6 (a build that tries to use it stops with a build error and the process exits with code 1); use `cleanup_output_files` [src: ucc-whatsnew].

## 12. OpenAPI output

Build writes `appserver/static/openapi.json` (needs valid globalConfig and `app.manifest`); served at `/en-GB/static/app/<app>/openapi.json`. Use it for generated clients and automated tests of the add-on's REST surface [src: ucc-openapi]. For the security-testing view of those endpoints see `security-testing.md`.

## 13. solnlib essentials

```python
from solnlib import log, conf_manager, credentials
from solnlib.modular_input import checkpointer          # singular "checkpointer"
```
[src: solnlib-log, solnlib-conf, solnlib-cred, solnlib-ckpt]
- **MUST** The module is `solnlib.modular_input.checkpointer` (singular). UCC's own docs say `modular_input.checkpointers`, and that doc URL is a 404 [src: ucc-libs, solnlib-ckpt].

| Need | API (signatures from the docs) |
|---|---|
| Logger | `log.Logs.set_context(directory=..., namespace=..., log_level=..., max_bytes=25000000, backup_count=5)`; `log.Logs().get_logger(name)` writes `<namespace>_<name>.log` (else `<name>.log`) under `$SPLUNK_HOME/var/log/splunk`, rotating, `propagate=False`; `log.Logs().set_level(level, name=None)` |
| Level from UI | `conf_manager.get_log_level(*, logger, session_key, app_name, conf_name, log_stanza='logging', log_level_field='loglevel', default_log_level='INFO')` |
| Proxy | `conf_manager.get_proxy_dict(logger, session_key, app_name, conf_name, proxy_stanza='proxy')` returns the stanza dict without `eai` keys |
| Conf read/write | `conf_manager.ConfManager(session_key, app, owner='nobody', scheme=None, host=None, port=None, realm=None)`; `.get_conf(name, refresh=False)`; `ConfFile.get(stanza_name, only_current_app=False)`, `.get_all()`, `.update(stanza_name, stanza, encrypt_keys=None)`, `.delete()`, `.stanza_exist()`, `.reload()` |
| Secrets | `credentials.CredentialManager(session_key, app, owner='nobody', realm=None, ...)`: `get_password(user)`, `set_password(user, password)`, `delete_password(user)`; secrets longer than 255 chars (`SPLUNK_CRED_LEN_LIMIT`) are split internally, so never parse `storage/passwords` by hand |
| Checkpoint (KV Store) | `checkpointer.KVStoreCheckpointer(collection_name, session_key, app, owner='nobody', ...)`; `.update(key, state)`, `.batch_update(states)`, `.get(key)`, `.delete(key)` |
| Checkpoint (file) | `checkpointer.FileCheckpointer(checkpoint_dir)` same methods |
| Dashboard metrics | `log.events_ingested(logger, "acme_widget_events://name", sourcetype, n_events, index, account=..., host=...)` |

Example:
```python
import import_declare_test  # noqa: F401
from solnlib import conf_manager, log
from solnlib.modular_input import checkpointer

APP = "acme_widget"
SETTINGS_CONF = "acme_widget_settings"   # generated README/<name>_settings.conf.spec

def build_context(session_key: str, input_name: str):
    logger = log.Logs().get_logger(f"{APP}_{input_name}")
    level = conf_manager.get_log_level(logger=logger, session_key=session_key, app_name=APP, conf_name=SETTINGS_CONF)
    logger.setLevel(level)
    proxy = conf_manager.get_proxy_dict(logger, session_key, APP, SETTINGS_CONF)
    ck = checkpointer.KVStoreCheckpointer(f"{APP}_checkpoints", session_key, APP)
    return logger, proxy, ck
```
- **MUST** Declare the KV Store collection (`collections.conf`) for `KVStoreCheckpointer` (`kvstore.md`); the docs example uses a collection name only (collection declaration requirement unverified in solnlib docs, but it is how KV Store works).
- **MUST (solnlib >=7.0.0)** `btool` access was removed; a valid `session_key` is mandatory for `get_splunk_host_info`, `get_splunkd_access_info`, `get_scheme_from_hec_settings`, `get_splunkd_uri`, `get_conf_key_value`, `get_conf_stanza`; `get_conf_key_value(conf_name, stanza, key, app_name, ...)` and `get_conf_stanza(conf_name, stanza, app_name, ...)` gained `app_name`; `get_session_key` was removed [src: solnlib-r7]. Pass `inputs.metadata["session_key"]` explicitly in modular inputs.
- **INFO** solnlib 8.0.0 adds `solnlib.observability.ObservabilityService` (OpenTelemetry counters `splunk.addon.events`, `splunk.addon.events.bytes`; silent fallback if no collector) [src: solnlib-r8].
- **SHOULD** Use `log.events_ingested` and the `log_*_error` helpers: UCC's monitoring dashboard needs solnlib >=5.2.0 (events) and >=5.0 (error categories; UCC >=5.46.0) [src: ucc-dash]. `modular_input_name` must be the full `name://stanza` form.

## 14. Version rules

| Rule | Detail |
|---|---|
| AppInspect UCC check | `check_for_ucc_framework_version` and `check_ucc_dependencies` run on Cloud vetting; their descriptions say no more than that the UCC framework version and its dependencies are checked [src: appinspect-notes]. |
| Minimum UCC for AppInspect | 6.3.0 in AppInspect 4.4.1 (`MINIMUM_UCC_VERSION`); the check catalogue does not print the number and the floor rises over time, so re-run AppInspect at each release. [src: appinspect-src] |
| Gold Standard currency | Use the latest UCC version for an add-on release whenever possible; otherwise at most six feature releases behind. [src: gold-pillars] |
| Python | UCC 6.x: `>=3.9,<3.14`; UCC 6 dropped 3.7 [src: ucc-whatsnew, pypi-json] |
| Reproducibility | Pin `splunk-add-on-ucc-framework==X.Y.Z` in CI; compare outputs between UCC versions with `scripts/compare_different_ucc_versions_output.sh` from the UCC repo [src: ucc-trouble] |

- **SHOULD** Upgrade UCC deliberately: read `whats_new` for breaking changes (6.0 removed `.uccignore`, `--ui-source-map`, custom menu, AMD `require`, `oauth_field`, `placeholder`) [src: ucc-whatsnew]; rebuild and diff the output.

## 15. Silent failures and gotchas

| Symptom | Cause | Fix |
|---|---|---|
| Build: `globalConfig file is not valid ... is not valid under any of the given schemas` | Two table layouts mixed, `validators` on an `index` entity, or another schema violation the message does not name | Section 4: validate against the installed schema and read the nested errors [src: skill-tests] |
| Build prints `KeyError: 'launcher'`, exits 0, `output/` is incomplete | `package/default/app.conf` has no `[launcher]` stanza | Add it; in CI check that `output/<addon>/app.manifest` exists [src: skill-tests] |
| Build: `No module named pip` | `ucc-gen` run through `uvx` or another environment without `pip` | Use a virtualenv [src: skill-tests] |
| AppInspect fails `check_modular_inputs_python_required` on a UCC add-on | `meta.supportedPythonVersion` not set | Section 5 [src: skill-tests] |
| `check_for_updates` stays `true` although `app.conf` says `false` | UCC's generated value wins | `meta.checkForUpdates: false` [src: skill-tests] |
| Add-on page shows generic "Something went wrong" | Import/syntax error in a `bin/` script not caught at build | Search `index=_internal source=*splunkd* (component=ModularInputs stderr) OR component=ExecProcessor OR component=PersistentScript`; narrow with `scheme IN (acme_widget_events*)` [src: ucc-trouble] |
| `ModuleNotFoundError` at run time | Package missing from `lib/requirements.txt` or no `import import_declare_test` first | Add both [src: ucc-trouble] |
| Input runs once, ignores interval | `use_single_instance` is True | Set False [src: ucc-trouble] |
| Edited generated file reverts | Rebuild overwrote it | Move logic to helper module / custom handler / `package/default/` file |
| Build error exit 1 after upgrading to UCC 6 | `.uccignore` present | Delete it; use `cleanup_output_files` [src: ucc-whatsnew] |
| Native lib import fails on another OS | Wheel built for the dev machine (macOS `.so`) | `os-dependentLibraries` [src: ucc-trouble, ucc-os] |
| New input reuses old checkpoint | Checkpoint not deleted on input removal | Custom handler `handleRemove` |
| `ImportError: urllib3 v2.0 only supports OpenSSL 1.1.1+` | urllib3 2.x on an old OpenSSL | `urllib3<2` [src: ucc-trouble] |
| Dashboard panels empty | `events_ingested` not called or solnlib <5.2.0 | Call it per batch; upgrade solnlib [src: ucc-dash] |

## 16. Verify

```bash
ucc-gen build --source package -o output --overwrite -v    # inspect "conflict" lines
python3 scripts/lint_app.py output/acme_widget --target cloud
ucc-gen package --path output/acme_widget -o dist          # or scripts/package_app.py output/acme_widget
splunk-appinspect inspect dist/acme_widget-1.0.0.tar.gz --mode precert --included-tags cloud
```
Then install and check `index=_internal source=*acme_widget*` and `| rest /servicesNS/nobody/acme_widget/...`; details in `testing-and-ci.md`.

## 17. Sources
| Tag | URL |
|---|---|
| ucc-quick | https://splunk.github.io/addonfactory-ucc-generator/quickstart/ |
| ucc-cmds | https://splunk.github.io/addonfactory-ucc-generator/commands/ |
| ucc-genfiles | https://splunk.github.io/addonfactory-ucc-generator/generated_files/ |
| ucc-dotconf | https://splunk.github.io/addonfactory-ucc-generator/dot_conf_files/ |
| ucc-meta | https://splunk.github.io/addonfactory-ucc-generator/metadata/ |
| ucc-config / ucc-inputs / ucc-table | .../configurations/ , .../inputs/ , .../table/ (same host/path root) |
| ucc-entity / ucc-components / ucc-valid | .../entity/ , .../entity/components/ , .../entity/validators/ |
| ucc-oauth / ucc-rest / ucc-hook | .../advanced/oauth_support/ , .../advanced/custom_rest_handler/ , .../custom_ui_extensions/standard/custom_hook/ |
| ucc-helper / ucc-alerts / ucc-dash / ucc-log / ucc-proxy | .../inputs/helper/ , .../alert_actions/ , .../dashboard/ , .../configurations/logging/ , .../configurations/proxy/ |
| ucc-reqs / ucc-os / ucc-addpkg / ucc-openapi | .../advanced/requirements/ , .../advanced/os-dependent_libraries/ , .../additional_packaging/ , .../openapi/ |
| ucc-whatsnew / ucc-trouble / ucc-libs | .../whats_new/ , .../troubleshooting/ , .../ucc_related_libraries/ |
| ucc-schema | https://github.com/splunk/addonfactory-ucc-generator `splunk_add_on_ucc_framework/schema/schema.json` (develop branch) |
| ucc-repo-tree | https://github.com/splunk/addonfactory-ucc-generator/tree/main/tests/testdata/test_addons/package_global_config_everything |
| solnlib-log / -conf / -cred / -ckpt / -r7 / -r8 | https://splunk.github.io/addonfactory-solutions-library-python/ (`log/`, `conf_manager/`, `credentials/`, `modular_input/checkpointer/`, `release_7_0_0/`, `release_8_0_0/`) |
| lib-readmes | https://github.com/splunk/addonfactory-ucc-library and addonfactory-solutions-library-python READMEs |
| pypi-json | https://pypi.org/pypi/<package>/json |
| gold | https://lantern.splunk.com/Manage_Performance_and_Health/Developing_add-ons_with_a_Gold_Standard_methodology |
| splunkbase-std | https://dev.splunk.com/enterprise/docs/releaseapps/splunkbase/approvalcriteria |
| appinspect-notes | https://dev.splunk.com/enterprise/reference/appinspect/appinspectcheck (AppInspect check catalogue; regenerate with `scripts/appinspect_catalog.py`) |
| appinspect-src | splunk-appinspect 4.4.1 (PyPI wheel), `splunk_appinspect/default_checks/check_addon_ucc_framework_config.py` |
| gold-pillars | https://dev.splunk.com/enterprise/docs/planapps/splunk-add-on-gold-standard/add-on-pillars |
| skill-tests | Builds made while writing this skill (2026-12-21) with `splunk-add-on-ucc-framework` 6.6.1 on Python 3.13: an add-on built, linted and passed through AppInspect; then variants with one thing removed or changed to see what the build does |

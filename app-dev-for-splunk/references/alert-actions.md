# Custom alert actions

Load this when building, reviewing or debugging a custom alert action (a script that Splunk runs when a saved search triggers) or an Adaptive Response action. Applies to Splunk Enterprise 10.4 and Splunk Cloud Platform; actions run on the search tier.

## Contents
1. How it works and file layout
2. alert_actions.conf
3. Script contract and minimal script
4. UI fragment and spec files
5. savedsearches.conf wiring and `sendalert`
6. Permissions, timeouts, deployment
7. Adaptive Response (Enterprise Security)
8. Silent failures and gotchas
9. Verify
10. Sources

Siblings: [python-runtime.md](python-runtime.md) (interpreter selection, vendoring, logging), [security.md](security.md) (secrets, TLS), [app-structure.md](app-structure.md) (default.meta, naming), [debugging.md](debugging.md), [cloud-requirements.md](cloud-requirements.md).

## 1. How it works and file layout

A scheduled search triggers, Splunk finds the stanza in `alert_actions.conf`, starts the script with `--execute`, and writes the payload to its stdin; the script does the work and exits. When the deployment is distributed, the search tier is where custom alert actions run. [src: caa-overview]

```
acme_widget/
├── default/alert_actions.conf                  # stanza acme_widget_notify
├── default/data/ui/alerts/acme_widget_notify.html
├── bin/acme_widget_notify.py                   # file name = stanza name
├── README/alert_actions.conf.spec              # documents param.*
├── README/savedsearches.conf.spec              # documents action.<name>.param.*
├── appserver/static/acme_widget_notify.png     # 48x48 PNG
└── metadata/default.meta                       # [alert_actions/acme_widget_notify] export = system
```

- **MUST**. Stanza name, script file name and HTML file name are the same string. Uniqueness of the stanza name is required globally, across the Splunk platform deployment; prefix with the app id. [src: caa-config] [src: caa-write] [src: caa-ui]
- **MUST**. Restart after changing `alert_actions.conf` or the HTML fragment: the docs say Splunk Enterprise needs a restart once configuration files have been modified on disk. Whether a refresh is enough is unverified. [src: caa-config] [src: caa-ui]

## 2. alert_actions.conf

```ini
# default/alert_actions.conf
[acme_widget_notify]
is_custom = 1
label = Acme Widget Notify
description = Post an alert summary to the Acme Widget webhook.
icon_path = acme_widget_notify.png
payload_format = json
python.version = python3
python.required = 3.13
maxtime = 1m
ttl = 600
param.webhook_url =
param.message = Alert $name$ fired
```

| Key | Values / default | Level | Why |
|---|---|---|---|
| `is_custom` | `1` | MUST | Marks the stanza as a framework action so it is listed in the UI. [src: alert-actions-spec] |
| `label`, `description` | text; label defaults to the stanza name | SHOULD | Shown in Trigger Actions. |
| `icon_path` | file in `appserver/static/` | SHOULD | The path is looked up in the `appserver/static` directory of the app that defines the action; 48x48 PNG recommended. [src: alert-actions-spec] [src: caa-config] |
| `payload_format` | `xml` (default) or `json` | MUST set `json` | Default is xml; json is parseable with the stdlib. Vetting runs `check_for_payload_format`, which accepts only `xml` or `json`. [src: appinspect-ref] The official Slack example sets `json`. [src: slack-example] |
| `python.version` | `python3` | MUST | Still checked by AppInspect and required by 10.1 and older; the dev guide says it must be `python3` for Splunk Cloud. [src: caa-config] [src: pycompat] [src: appinspect-ref] |
| `python.required` | comma list, e.g. `3.13` or `3.9, 3.13` | MUST | Only read on 10.2+; older versions ignore it. `check_alert_actions_conf_python_required`. List every version you tested. [src: pycompat] [src: appinspect-ref] |
| `alert.execute.cmd`, `alert.execute.cmd.arg.<n>` | script in `bin/` or a `.path` pointer file | INFO | Needed only for a non-default launcher; a `*.py` is run with the bundled interpreter; env vars are substituted in pointer files and args. [src: alert-actions-spec] |
| `maxtime` | `<int>[s|m|h|d]`, default `5m` | SHOULD lower | Action is aborted after this; "should have a brief runtime". [src: alert-actions-spec] [src: caa-write] |
| `ttl` | seconds or `<n>p`; default for script 600 | INFO | Minimum lifetime of search artifacts once the action fires; the results file lives there. [src: alert-actions-spec] |
| `maxresults` | default 10000 | INFO | Global cap on results sent through alerts. |
| `forceCsvResults` | `auto` (default), `true`, `false` | INFO | `auto` writes CSV when `command` starts with `sendalert` or contains `$results.file$`; the script reads `results.csv.gz`. [src: alert-actions-spec] [src: sendalert] |
| `param.<name>` | default value | SHOULD | Each defines a payload field under `configuration`. Document in the spec file. [src: caa-config] |

- **MUST**. Non-Python launchers: Cloud rejects Windows `.bat/.cmd/.exe` and JavaScript (`check_js_custom_alert_actions`, `check_that_app_contains_any_windows_specific_components`). Enterprise also accepts `.sh`, `.js`, extensionless executables, but write Python. [src: caa-write] [src: appinspect-ref]
- **MUST**. The script file must exist and be Python 3 compatible (`check_alert_actions_exe_exist`); `alert.execute.cmd` targets are screened against Cloud security policy (`check_alert_actions_conf_for_alert_execute_cmd_properties`). Do not use the built-in "run a script" action in vetted apps (`check_for_run_script_alert_action`). [src: appinspect-ref]
- **MUST NOT**. Put secrets in `param.*` defaults. Values entered in the UI are stored in `savedsearches.conf` in clear text; keep tokens in `storage/passwords` and pass only a reference (section 3).

## 3. Script contract and minimal script

- **MUST**. Check `sys.argv[1] == "--execute"`: the execution mode is signalled by the string `--execute`, which Splunk Enterprise passes to the alert action script as an argument. [src: caa-write]
- **MUST**. Read the payload from stdin; format follows `payload_format`. [src: caa-write]
- **INFO**. Payload content (dev guide): splunkd session key, splunkd management URL, search ID, saved search name, path to the results file, URL to the results, plus the action configuration from `alert_actions.conf` and `savedsearches.conf`. XML element names shown: `server_host`, `server_uri`, `session_key`, `results_file`, `results_link`. JSON keys confirmed by the official Slack script: `configuration` (dict of `param.*`), `result` (first result row), `search_name`, `results_link`. Other JSON key names (`sid`, `app`, `owner`, `session_key`, `server_uri`, `results_file`) are expected to mirror the XML names but are unverified; always use `payload.get()`. [src: caa-write] [src: slack-example]
- **MUST**. Exit non-zero on failure so the failure is visible; exit 0 only when the work succeeded. The dev template exits 0 on success. [src: caa-write] [src: slack-example]
- **MUST NOT**. Log the payload or `configuration` unredacted: it carries `session_key` and every param. The Slack example masks `webhook_url` with `****` before logging. [src: slack-example]
- **MUST**. Keep TLS verification on for outbound calls; never `verify=False` or an unverified `ssl` context (AppInspect `check_for_insecure_http_calls_in_python`). [src: appinspect-ref]
- **SHOULD**. Log to stderr with a level prefix (`INFO`, `WARN`, `ERROR`); for modular inputs Splunk writes stderr to `splunkd.log`. That stderr from an alert action also lands there is not stated on any fetched page (unverified). [src: mi-logging]
- **SHOULD**. Validate every param (scheme, host, length) before use; values can come from any user who can edit a saved search.

```python
# bin/acme_widget_notify.py -- stdlib only, Python 3.9 and 3.13 compatible
# No shebang: Splunk starts the script with its own interpreter (python.required / python.version).
import json
import sys
import ssl
import urllib.error
import urllib.parse
import urllib.request

SECRET_KEYS = {"webhook_url", "token", "password", "session_key"}
EXIT_BAD_PAYLOAD, EXIT_BAD_CONFIG, EXIT_DELIVERY = 2, 3, 4


def log(level, msg):
    sys.stderr.write("%s %s\n" % (level, msg))
    sys.stderr.flush()


def redact(obj):
    """Return a deep copy with secret values masked; use for ALL logging."""
    if isinstance(obj, dict):
        return {k: ("****" if k in SECRET_KEYS else redact(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redact(v) for v in obj]
    return obj


def validate(payload):
    cfg = payload.get("configuration")
    if not isinstance(cfg, dict):
        raise ValueError("payload has no 'configuration' object")
    url = (cfg.get("webhook_url") or "").strip()
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise ValueError("webhook_url must be an https URL with a host")
    message = (cfg.get("message") or "Splunk alert").strip()[:1000]
    return url, message


def deliver(url, body):
    req = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    ctx = ssl.create_default_context()          # verifies certificate and hostname
    with urllib.request.urlopen(req, timeout=20, context=ctx) as resp:
        if not 200 <= resp.status < 300:
            raise RuntimeError("endpoint returned HTTP %s" % resp.status)


def main():
    try:
        payload = json.loads(sys.stdin.read())
    except ValueError as exc:
        log("FATAL", "invalid JSON payload: %s" % exc)
        return EXIT_BAD_PAYLOAD
    # DEBUG lines are dropped at the default INFO level; redact anyway
    log("DEBUG", "configuration=%s" % json.dumps(redact(payload.get("configuration", {}))))
    try:
        url, message = validate(payload)
    except ValueError as exc:
        log("ERROR", "invalid configuration: %s" % exc)
        return EXIT_BAD_CONFIG
    body = {"text": message, "search_name": payload.get("search_name"),
            "link": payload.get("results_link"), "result": payload.get("result", {})}
    try:
        deliver(url, body)
    except (urllib.error.URLError, RuntimeError, OSError) as exc:
        # str(exc) can contain the URL; log only the exception type
        log("ERROR", "delivery failed (%s) for search %r" % (type(exc).__name__, payload.get("search_name")))
        return EXIT_DELIVERY
    log("INFO", "delivered alert for search %r" % payload.get("search_name"))
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--execute":
        sys.exit(main())
    log("FATAL", "Unsupported execution mode (expected --execute)")
    sys.exit(1)
```

- **SHOULD**. For tokens, store the secret with the setup page (setup-pages.md) and read it at run time using the payload `session_key`: `splunklib.client.connect(token=payload["session_key"], app="acme_widget", owner="nobody")` then `service.storage_passwords`, matching `realm` and `username`; `clear_password` is exposed on the entry. The SDK `connect` verifies TLS by default (`verify` defaults to True), so splunkd's certificate must be trusted; do not switch verification off. Vendor the SDK into `bin/lib` (python-runtime.md). The payload-session-key pattern is unverified on a fetched page; the SDK calls are from the SDK source. [src: sdk-client]
- **INFO**. The dev guide template uses a class with `execute()`; any structure works as long as the contract above holds. [src: caa-write]

## 4. UI fragment and spec files

`default/data/ui/alerts/acme_widget_notify.html`, restart afterwards. [src: caa-ui]

```html
<form class="form-horizontal form-complex">
  <splunk-control-group label="Webhook URL" help="HTTPS endpoint that receives the alert.">
    <splunk-text-input name="action.acme_widget_notify.param.webhook_url" id="acme_webhook_url"></splunk-text-input>
  </splunk-control-group>
  <splunk-control-group label="Message" help="Text to send. Tokens such as $name$ are allowed.">
    <splunk-text-area name="action.acme_widget_notify.param.message" id="acme_message"></splunk-text-area>
  </splunk-control-group>
</form>
```

- **MUST**. Input `name` equals the `savedsearches.conf` key `action.<action>.param.<param>` exactly, or the value never reaches the payload: per the docs, the name of the input has to match the one the `savedsearches.conf` file specifies for the parameter. [src: caa-ui]
- **MUST NOT**. Scripts or other active constructs: the interface is static HTML markup and nothing else (a dynamic drop-down is the only exception). [src: caa-ui]
- **INFO**. Elements: `<splunk-control-group label help>`, `<splunk-text-input>`, `<splunk-text-area>`, `<splunk-select>` and `<splunk-radio-input>` with `<option>`, `<splunk-color-picker>`, `<splunk-search-dropdown name search>`. Static links use `{{ SPLUNKWEB_URL_PREFIX }}`. [src: caa-ui]
- **SHOULD**. Document params for admins:

```
# README/alert_actions.conf.spec
[acme_widget_notify]
param.webhook_url = <string>
* HTTPS endpoint that receives the alert. Required.
param.message = <string>
* Message text. Default: Alert $name$ fired
```

```
# README/savedsearches.conf.spec
action.acme_widget_notify = <boolean>
* Enable the Acme Widget Notify action for this search.
action.acme_widget_notify.param.webhook_url = <string>
* Required. HTTPS endpoint.
action.acme_widget_notify.param.message = <string>
* Message text.
```
The chat-room example on the UI page shows the spec form `action.chat.param.room = <string>` with `*` lines. [src: caa-ui] [src: caa-config]

## 5. savedsearches.conf wiring and `sendalert`

```ini
# default/savedsearches.conf (ships disabled)
[Acme Widget Errors]
search = index=acme_widget_events level=ERROR | stats count by host
dispatch.earliest_time = -15m
dispatch.latest_time = now
cron_schedule = */15 * * * *
enableSched = 1
disabled = 1
counttype = number of events
relation = greater than
quantity = 0
alert.track = 1
action.acme_widget_notify = 1
action.acme_widget_notify.param.webhook_url = https://hooks.example.com/acme
action.acme_widget_notify.param.message = Errors on $result.host$
```

- **INFO**. `action.<action_name> = <boolean>` enables the action; `action.<action_name>.<parameter> = <value>` replaces, for this saved search only, the `<parameter>` that the `alert_actions.conf` file defines for the action with a new `<value>`. [src: savedsearches-spec]
- **SHOULD**. Ship alerts `disabled = 1` and without real endpoints; reason: they would fire on install before configuration.
- **MUST**. Keep `cron_schedule` sane (`check_for_gratuitous_cron_scheduling`: fewer than five asterisks) and do not use `action.script.filename`, `action.populate_lookup` (`check_for_sched_saved_searches_action_script_filename`, `check_for_saved_searches_populate_lookup`). [src: appinspect-ref]
- **INFO**. `sendalert` invokes the action from SPL: `... | sendalert acme_widget_notify param.webhook_url="https://..." param.message="hi"`. Syntax: `sendalert <alert_action_name> [results_link=<url>] [results_path=<path>] [param.<name>=<"value">...]`. It reads `alert_actions.conf`, applies token replacement, builds the payload, runs the script, honours `maxtime`. [src: sendalert]
- **MUST**. Role needs the `run_sendalert` capability; the command is flagged risky and triggers SPL safeguards. [src: sendalert]
- **INFO**. In a saved search `sendalert` runs once; in an ad hoc search the Statistics preview can call it several times, so turn preview off when testing. [src: sendalert]
- **INFO**. The saved-search spec text lists `email | populate_lookup | script | summary_index` as action names, but custom names work through the framework. [src: savedsearches-spec] [src: caa-ui]

## 6. Permissions, timeouts, deployment

- **MUST**. Export so users in other apps (Search & Reporting) can pick the action: `[alert_actions/acme_widget_notify]` with `export = system` in `metadata/default.meta` and ACLs naming `admin` and `sc_admin`. The dev guide shows the all-types form `[alert_actions]`; the per-object form follows the `[<object type>/<object name>]` convention of `default.meta` (`app-structure.md`). [src: caa-config]
- **INFO**. Runtime limit: default `maxtime` 5 minutes; the script is "forced to terminate" past it. Scripts run once per triggered alert. [src: caa-write] [src: alert-actions-spec]
- **SHOULD**. Treat the script as untrusted-input code: it runs with splunkd's OS account; never build shell commands from params. See security.md.
- **INFO**. Install on search heads (search tier). On a search head cluster the deployer distributes the app. [src: caa-overview]

## 7. Adaptive Response (Enterprise Security)

- **INFO**. An Adaptive Response (AR) action is an alert action built on the Common Action Model (CAM): helper `$SPLUNK_HOME/etc/apps/Splunk_SA_CIM/lib/cim_actions.py`, plus a `param._cam` JSON attribute in the stanza (keys `category`, `task`, `subject`, `technology`, `supports_adhoc`, `drilldown_uri`, `field_name_params`, `required_params`). [src: cam]
- **INFO**. Actions started with the default `sendalert` command can also run ad hoc from Incident Review; `supports_adhoc` defaults to false. Result events carry `orig_action_name`, `orig_sid`, `orig_rid`. [src: ar-framework] [src: cam]
- **SHOULD**. One action, one task; chain actions with `addevent()` / `writevents()` events instead of branching inside one action. [src: ar-framework]
- **INFO**. On Cloud, actions that must reach the customer network need the AR relay and distributed actions. Declare `Splunk_SA_CIM` as a dependency (inferred, unverified). [src: ar-framework]
- **SHOULD**. Use Add-on Builder or the CAM library only when ES integration is a requirement; otherwise the plain contract above is simpler.

## 8. Silent failures and gotchas

| Symptom | Cause | Fix |
|---|---|---|
| Action missing from Trigger Actions | `is_custom` absent, not exported, or no restart | Section 2, section 6, restart |
| Param empty in the payload | UI input name differs from `action.<a>.param.<p>` | Match names exactly |
| Script never runs / "unsupported mode" | Missing `--execute` branch | Section 3 |
| Works on 10.2+, breaks on 10.1 | Only `python.required` set | Add `python.version = python3` |
| Action killed mid-run | Over `maxtime` (5 m default) | Shorten work or raise `maxtime` deliberately |
| Secrets appear in logs | Payload logged raw | Use `redact()` |
| Alert fires on install | Saved search shipped enabled | `disabled = 1` |
| Results file missing | `forceCsvResults` false | Leave `auto`, or use `sendalert` |

## 9. Verify

```bash
# 1. Contract test without Splunk
echo '{"search_name":"t","configuration":{"webhook_url":"https://example.invalid/x","message":"hi"},"result":{"host":"a"}}' \
  | python3 bin/acme_widget_notify.py --execute; echo "exit=$?"     # expect non-zero here (no endpoint)
python3 bin/acme_widget_notify.py; echo "exit=$?"                   # expect exit=1
```
```spl
| makeresults | sendalert acme_widget_notify param.webhook_url="https://hooks.example.com/acme" param.message="test"
index=_internal acme_widget_notify (ERROR OR FATAL OR WARN)
```
- Check the saved search's scheduler history in Settings > Searches, reports, and alerts (alert actions and triggered alerts) and the internal logs for the action name; the exact component name for alert-action output is unverified. Then `splunk-appinspect inspect acme_widget --mode precert`.

## 10. Sources

| Tag | URL |
|---|---|
| caa-overview | https://dev.splunk.com/enterprise/docs/devtools/customalertactions/ |
| caa-config | https://dev.splunk.com/enterprise/docs/devtools/customalertactions/configappcaa |
| caa-write | https://dev.splunk.com/enterprise/docs/devtools/customalertactions/writescriptcaa |
| caa-ui | https://dev.splunk.com/enterprise/docs/devtools/customalertactions/createuicaa |
| alert-actions-spec | https://help.splunk.com/en/splunk-enterprise/administer/admin-manual/10.4/configuration-file-reference/10.4.1-configuration-file-reference/alert_actions.conf |
| savedsearches-spec | https://help.splunk.com/en/splunk-enterprise/administer/admin-manual/10.4/configuration-file-reference/10.4.1-configuration-file-reference/savedsearches.conf |
| sendalert | https://help.splunk.com/en/splunk-enterprise/search/spl-search-reference/10.4/search-commands/sendalert |
| slack-example | https://github.com/splunk/splunk-app-examples/tree/master/custom_alert_actions/slack_alerts (read via raw.githubusercontent.com) |
| pycompat | https://dev.splunk.com/enterprise/docs/developapps/python-compatibility/specify-python-compatibility |
| appinspect-ref | https://dev.splunk.com/enterprise/reference/appinspect/appinspectcheck |
| mi-logging | https://help.splunk.com/en/splunk-enterprise/developing-views-and-apps-for-splunk-web/10.4/modular-inputs/set-up-logging |
| ar-framework | https://dev.splunk.com/enterprise/docs/devtools/enterprisesecurity/adaptiveresponseframework |
| cam | https://help.splunk.com/en/data-management/common-information-model/8.7/using-the-common-information-model/use-the-common-action-model-to-build-custom-alert-actions |
| sdk-client | https://raw.githubusercontent.com/splunk/splunk-sdk-python/master/splunklib/client.py |
| appinspect-src | splunk-appinspect 4.4.1 (PyPI wheel), `splunk_appinspect/default_checks/check_alert_actions_config.py` |

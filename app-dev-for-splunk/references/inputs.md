# Data inputs: modular inputs, scripted inputs, and when to use neither

Load this when an app has to bring data into Splunk. It covers choosing the mechanism, the two registrations a modular input needs, the script contract, checkpointing, credentials, where inputs may run, and the failures Splunk does not report. For add-ons with several inputs and a configuration UI, build with UCC instead ([ucc-framework.md](ucc-framework.md)); for parsing the data once it arrives see [data-onboarding.md](data-onboarding.md).

## Contents
1. Choose the mechanism
2. Design decisions before code
3. Files and the two registrations
4. Script contract
5. Reference implementation
6. Checkpointing
7. Process model and `interval`
8. Credentials and configuration
9. Where inputs run
10. Scripted inputs
11. Rules for Cloud and AppInspect
12. Silent failures and gotchas
13. Verify
14. Sources

## 1. Choose the mechanism

| Situation | Use | Why |
|---|---|---|
| Data is in files on a host | `monitor://` on a forwarder, no code | Splunk already tracks file offsets and rotation |
| The source can push over HTTPS | HTTP Event Collector, created by the admin | No polling process to operate; scales on the indexing tier |
| Poll an API or service, with parameters, validation and state | Modular input | Structured parameters in Splunk Web, validation before save, checkpoint directory, session key |
| Several inputs, accounts, proxy and logging settings, encrypted fields | UCC-generated modular inputs | Splunk's recommended framework for add-ons; generates UI, REST handlers and confs [src: gold] |
| One fixed script whose stdout is the data | Scripted input | No SDK, no parameters, no validation, no checkpoint help |

- **MUST** An app cannot ship a HEC token or a global `[http]` stanza; the administrator creates tokens (through ACS on Cloud). `check_inputs_conf_for_http_inputs`, `check_inputs_conf_for_http_global_usage` [src: ai-catalog]
- **SHOULD** Use the least machinery that works: a conf-only input beats a script, the SDK beats hand-written protocol code. [src: upstream-app-builder]

## 2. Design decisions before code

An input can pass every mechanical check and still produce numbers that mean nothing. Decide and write down:

- **Entity or event id.** The stable identifier of one item at the source, so duplicates can be recognised.
- **Snapshot or event stream.** A poller that re-emits current state every interval is not an append-only log: `count` then measures polls, not things. Decide which you have, and whether downstream searches need `dc(id)` or `latest()`.
- **`_time`.** Source timestamp or poll time. They diverge for backfill and late data, and the time picker filters on `_time`.
- **Resume point.** What the checkpoint stores (cursor, last id, last timestamp) and what happens when it is lost: re-read everything, or start from now.
- **Volume and failure.** Page size, rate limits, timeout, retry with backoff, what to do on partial failure.
- **Sourcetype and index.** One sourcetype per event format, named `vendor:product:kind`; the index is the administrator's choice, never hard-coded.

Verify on a sample before building dashboards: `... | stats count dc(<id_field>)` shows which regime you are in. [src: upstream-app-builder]

## 3. Files and the two registrations

```
acme_widget/
├── bin/acme_widget_events.py            # file name = scheme name
├── bin/lib/                             # vendored splunklib and friends
├── README/inputs.conf.spec              # registers the scheme (input type)
└── default/inputs.conf                  # scheme defaults, optional instances
```

Splunk tracks two independent things, and each fails silently on its own:

1. **Scheme** (the input type exists): discovered from `README/inputs.conf.spec` and the script's `--scheme` output.
2. **Instance** (a configured input runs): a `[<scheme>://<name>]` stanza in `inputs.conf`, shipped or created by the user.

```
# README/inputs.conf.spec
[acme_widget_events://<name>]
base_url = <string>
* Base URL of the Acme Widget API. Must start with https://
credential_name = <string>
* Name of the secret stored for this app (realm acme_widget). Never the secret itself.
```

```ini
# default/inputs.conf
[acme_widget_events]
python.version = python3
python.required = 3.13
sourcetype = acme:widget:events
interval = 300
disabled = 1
```

- **MUST** The spec stanza is written `[<scheme>://<name>]` with the literal text `<name>`, and declares at least one parameter. A bare `[<scheme>]`, an instance name in place of `<name>`, or an empty stanza is skipped without any message and the input type never appears. [src: upstream-app-builder]
- **MUST** An instance stanza is `[<scheme>://<instance>]`. In `inputs.conf` a bare `[<scheme>]` is only the scheme's default stanza; it does not start anything. [src: mi-config] [src: upstream-app-builder]
- **MUST** One script in `bin/` per scheme, named after it; a spec entry for every scheme; parameters in the spec match the scheme's arguments. `check_modular_inputs_scripts_exist_for_cloud` [src: cloudready]
- **MUST** Put `python.version` and `python.required` on the scheme stanza (and on any instance stanza you ship). AppInspect reads `python.version` there. [src: ai-source]
- **MUST** Scheme names are global to the instance. If two apps define the same name, the first one scanned wins and the other never runs, with one `ERROR SpecFiles ... has been redefined` line in `splunkd.log` and nothing in the REST API. Prefix with the app id. Reserved names: `batch`, `fifo`, `monitor`, `script`, `splunktcp`, `tcp`, `udp`. [src: upstream-app-builder] [src: mi-config]
- **SHOULD** Ship inputs disabled (`disabled = 1` on the scheme stanza, or ship no instance at all) when they need credentials or tenant-specific settings: an enabled input on a fresh install can only fail, and on a search head cluster it starts on every member.

## 4. Script contract

Splunk starts the script in one of three ways:

| Invocation | Purpose | Script must |
|---|---|---|
| `script.py --scheme` | Introspection at start-up | Print the scheme XML to stdout and exit 0 |
| `script.py --validate-arguments` | Before a new input is saved, when external validation is on; one item as XML on stdin | Exit 0, or exit non-zero with an error message |
| `script.py` (no arguments) | Run; configuration XML on stdin | Write events to stdout as `<stream><event>...</event></stream>` |

Run-time stdin (per-stanza mode):

```xml
<input>
  <server_host>sh1</server_host>
  <server_uri>https://127.0.0.1:8089</server_uri>
  <session_key>...</session_key>
  <checkpoint_dir>/opt/splunk/var/lib/splunk/modinputs/acme_widget_events</checkpoint_dir>
  <configuration>
    <stanza name="acme_widget_events://prod">
      <param name="base_url">https://api.example.com</param>
      <param name="credential_name">prod_api</param>
    </stanza>
  </configuration>
</input>
```

[src: mi-config] With `splunklib.modularinput` you subclass `Script` and implement `get_scheme()`, optionally `validate_input(definition)`, and `stream_events(inputs, ew)`; the SDK does the XML. `self.service` is a ready `splunklib.client.Service` built from the session key.

- **MUST** stdout is the event transport. Never `print()` for debugging: it corrupts the stream. Log through `logging` or `ew.log(EventWriter.INFO, "...")` (stderr goes to `splunkd.log`). [src: mi-logging]
- **MUST** If `--scheme` crashes (an import error is enough), the input type vanishes from Splunk Web with no visible error. Run it by hand before installing. [src: upstream-app-builder]
- **MUST** Never write the stdin payload to a log: it contains the session key.
- **SHOULD** Turn on `use_external_validation` and reject bad parameters in `validate_input` (URL scheme, lengths, allowed characters). Validate again at run time: a stanza can also be written through REST or a conf file without passing your validation.

## 5. Reference implementation

`python3 scripts/scaffold_app.py <dir> --id acme_widget --label "Acme Widget" --modinput events` generates a working input with every rule in this file applied: `bin/lib` bootstrap, scheme with validation, scoped credential lookup, atomic checkpoint, rotating log file, spec and conf. The parts that are easy to get wrong:

```python
def stream_events(self, inputs, ew):
    checkpoint_dir = inputs.metadata.get("checkpoint_dir", "")
    for stanza, params in inputs.inputs.items():          # one item per configured input
        try:
            self.collect(stanza, params, checkpoint_dir, ew)
        except Exception:                                   # one bad input must not stop the others
            logger.exception("collection failed input=%s", stanza)

def collect(self, stanza, params, checkpoint_dir, ew):
    state = self.load_checkpoint(checkpoint_dir, stanza)
    for record in fetch(params, since=state.get("since")):  # HTTPS, verified TLS, timeout
        ew.write_event(Event(
            data=json.dumps(record, separators=(",", ":")),
            stanza=stanza,
            time=record["time"],                             # the source's timestamp
            sourcetype=params.get("sourcetype") or "acme:widget:events",
        ))
        state["since"] = record["time"]
    self.save_checkpoint(checkpoint_dir, stanza, state)      # only after the events were written
```

- **MUST** Set the event time in the stream (`time=` on the `Event`, a UTC epoch value; fractions are allowed). For events that carry it, the body of the event is not read for a timestamp; without it Splunk falls back to the arrival time. The timestamp settings in `props.conf` are therefore a fallback, not what decides `_time` here. [src: mi-stream]
- **MUST** Set `SHOULD_LINEMERGE = false` for the sourcetype: it keeps events from being merged, and a timestamp in the event then does not replace the value set with the `<time>` tag. [src: mi-stream]
- **SHOULD** Convert the source's timestamp to epoch in the script, where the format can be handled and tested, and log records whose time cannot be parsed.

## 6. Checkpointing

- **MUST** Read `checkpoint_dir` from the input definition; never hard-code it. Checkpoint files are one of the two places outside the app directory an app may write. [src: mi-checkpoint] [src: cloudvetting]
- **MUST** Save progress only after the corresponding events have been written, and write atomically (temp file plus `os.replace`). A checkpoint saved first loses data on a crash; a half-written file loses the position.
- **SHOULD** Key the checkpoint by stanza name (hash it for a safe file name) so two inputs never share state, and delete it when the input is deleted.
- **SHOULD** Prefer a KV Store collection for state when the input can move between hosts or search head cluster members: files stay on the host that wrote them. Splunk lists modular input checkpoints as a KV Store use case and its Gold Standard asks for it. [src: kvstore-dev] [src: gold]
- **INFO** `splunklib` has no checkpoint helper; `solnlib.modular_input.checkpointer` provides file and KV Store implementations. [src: upstream-app-builder] [src: solnlib-ckpt]
- **MUST** A KV Store checkpoint needs KV Store running on the instance that runs the input. Universal forwarders have none, and it can be switched off on a heavy forwarder; the pages read do not say what a given deployment has, so check on the collection node (`splunk show kvstore-status`) and name the requirement in the README. Where it is not available, use the file checkpoint.

## 7. Process model and `interval`

- **INFO** `use_single_instance = False` (default): one process per input stanza, re-started every `interval`. `True`: one process for all stanzas of the scheme, started once; `interval` is then ignored and your code owns the loop and must iterate `inputs.inputs`. [src: mi-config] [src: ucc-trouble]
- **INFO** `interval` is seconds (fractions allowed) or a five-field cron expression; `0` restarts the script as soon as it exits; `-1` runs it once at start-up; default 60. A cron schedule does not run at start-up. These semantics are documented for scripted inputs and apply to the implicit `interval` parameter of modular inputs. [src: inputs-conf-spec]
- **SHOULD** For a long-running loop, handle termination, sleep between polls, and keep no state only in memory: everything resets on restart, and Cloud requires inputs to survive restarts through checkpoints. [src: cloudready]
- **INFO** All active modular inputs reload whenever another app is enabled, disabled or updated. Expect to be restarted. [src: mi-config]

## 8. Credentials and configuration

- **MUST** Parameters in `inputs.conf` are clear text. Pass the name of a credential, never the secret, and read the secret from `storage/passwords` at run time. [src: secret-dev]
- **MUST** `self.service` is not bound to an app, and an unscoped service does not list credentials stored in the app's namespace: the lookup returns nothing and raises no error. Build a scoped service from the same token: [src: upstream-app-builder]

```python
scoped = client.Service(token=self.service.token, host=self.service.host, port=self.service.port,
                        scheme=self.service.scheme, owner="nobody", app="acme_widget")
secret = next((c.clear_password for c in scoped.storage_passwords
               if c.realm == "acme_widget" and c.username == name), None)
```

- **SHOULD** Read shared settings (proxy, log level) from the app's custom conf through REST at run time rather than caching them: `reload.<conf> = simple` promises that the code reads fresh values.

## 9. Where inputs run

| Deployment | Where the input runs | Consequence for the author |
|---|---|---|
| Enterprise, distributed | Heavy forwarder or a dedicated collection node | Document it; search heads and indexers get the app without enabled inputs |
| Search head cluster | Do not configure inputs there: data collection by an add-on is not supported on a cluster, only its search-time functionality is, and every member would collect | Ship disabled; `run_only_one` exists in the spec but is "Currently not supported" [src: addon-install] [src: inputs-conf-spec] |
| Deployment server pushing to several forwarders | A configured polling input on each of them duplicates data | Deploy unconfigured, enable on one [src: addon-install] |
| Splunk Cloud, Classic | Inputs Data Manager; `inputs.conf` is not distributed to search heads; private apps cannot be self-installed on the IDM | Support request, or run on a customer heavy forwarder [src: custominputs] [src: cloud-private-apps] |
| Splunk Cloud, Victoria | On the search heads, on every one of them | Ship disabled; make the input safe to enable on exactly one [src: custominputs] [src: cloud-private-apps] |

- **SHOULD** Support both Cloud Experiences: Splunk chooses the Experience, and an app that only works with an IDM breaks on Victoria. [src: deploy-arch]
- **INFO** None of the pages read describes a supported way to pin an input to one search head on Victoria. What an author controls: ship the input disabled, make collection idempotent (a shared KV Store checkpoint, de-duplication on a record id), and give the administrator a search that shows duplicates, for example `... | stats count by <record id> | where count > 1`. Whether a given stack starts an enabled input once or on every search head has to be observed on that stack.

## 10. Scripted inputs

```ini
# default/inputs.conf
[script://$SPLUNK_HOME/etc/apps/acme_widget/bin/acme_widget_poll.py]
interval = 300
sourcetype = acme:widget:poll
disabled = 1
python.version = python3
python.required = 3.13
```

- **INFO** stdout is ingested raw, line by line, with no framing; event boundaries and timestamps come from `props.conf` like any text source. A new process starts every interval. [src: upstream-app-builder]
- **INFO** `passAuth = <user>` makes Splunk hand the script a session key for that user on stdin: the bare key, no XML. Use the least-privileged user that works and never log it. [src: inputs-conf-spec] [src: upstream-app-builder]
- **MUST** Script in the app's `bin/`; no `.path` pointer files on Cloud; no management tasks. `check_scripted_inputs_cmd_path_pattern`, `check_for_scripted_inputs` [src: cloudready]
- **SHOULD** Move to a modular input as soon as the script needs parameters, validation, credentials or state.

## 11. Rules for Cloud and AppInspect

- **MUST** `python.required` and `python.version` set (`check_modular_inputs_python_required`, `check_scripted_inputs_python_required`); no JavaScript inputs (`check_js_use_in_modular_inputs`); no inputs that perform management tasks (`check_for_modular_inputs`). [src: ai-catalog]
- **MUST** Prohibited in `inputs.conf`: `[default]`, `[tcp://]`, `[udp://]`, `[splunktcp]`, `[SSL]`, `[fschange:]`, `[fifo://]`, `[remote_queue:]`, Windows inputs; `[batch://]` only with `move_policy = sinkhole`. Full table in [cloud-requirements.md](cloud-requirements.md). [src: cloudready]
- **MUST** Outbound calls: HTTPS on 443, certificate verification on, no UDP, timeouts set. Detail in [security.md](security.md) section 7.

## 12. Silent failures and gotchas

| Symptom | Cause | Fix |
|---|---|---|
| Input type missing under Settings > Data inputs, no error anywhere | Spec stanza not in `[scheme://<name>]` form, or without parameters; or `--scheme` crashed | Fix the spec; run `--scheme` by hand; restart |
| Type is listed, configured input produces nothing, logs are empty | `inputs.conf` stanza is `[scheme]` instead of `[scheme://name]`, or the input is disabled | Fix the header; check the instance through REST (section 13) |
| `ModuleNotFoundError: splunklib` in `splunkd.log` | SDK not vendored | [python-runtime.md](python-runtime.md) section 4 |
| Events contain stray text; XML errors in `splunkd.log` | `print()` to stdout | Use the logger |
| Credential "not found" although it is stored | Unscoped `self.service` | Scoped service (section 8) |
| Input runs once and never again | `use_single_instance = True` with code that returns | Loop yourself or set it to False |
| Duplicate events | Enabled on several search heads or forwarders; checkpoint lost or shared | Section 9; key checkpoints by stanza |
| Data gap after a crash | Checkpoint saved before the events were written | Save after writing |
| Another app's input with the same name never runs | Scheme name collision, first app wins | Prefix scheme names |
| New script not picked up | New schemes and new scripts need a restart; new instances of a known scheme do not | `splunk restart` once |

## 13. Verify

```bash
cd $SPLUNK_HOME/etc/apps/acme_widget
$SPLUNK_HOME/bin/splunk cmd python3 bin/acme_widget_events.py --scheme                 # valid XML, no traceback
$SPLUNK_HOME/bin/splunk btool inputs list acme_widget_events --debug                  # effective config and its source file
$SPLUNK_HOME/bin/splunk cmd splunkd print-modinput-config --debug acme_widget_events acme_widget_events://prod
# scheme registered?  instance registered and enabled?   (auth setup: debugging.md)
curl -sk --netrc-file ~/.netrc.splunk-dev "https://localhost:8089/services/data/modular-inputs?output_mode=json&count=0"
curl -sk --netrc-file ~/.netrc.splunk-dev "https://localhost:8089/services/data/inputs/acme_widget_events?output_mode=json"
```

```spl
index=_internal source=*splunkd.log (component=ModularInputs OR component=ExecProcessor) acme_widget_events
index=_internal source=*acme_widget.log
index=<your_index> sourcetype=acme:widget:events | stats count dc(id) min(_time) max(_time)
```

Done means: one real collection cycle completed, events are in the intended index and sourcetype with correct `_time`, a restart does not duplicate or lose events, and the app log is clean.

## 14. Sources

| Tag | Source |
|---|---|
| mi-config | https://help.splunk.com/en/splunk-enterprise/developing-views-and-apps-for-splunk-web/10.4/modular-inputs/modular-inputs-configuration |
| mi-checkpoint | https://help.splunk.com/en/splunk-enterprise/developing-views-and-apps-for-splunk-web/10.4/modular-inputs/data-checkpoints |
| mi-logging | https://help.splunk.com/en/splunk-enterprise/developing-views-and-apps-for-splunk-web/10.4/modular-inputs/set-up-logging |
| mi-stream | https://help.splunk.com/en/splunk-enterprise/developing-views-and-apps-for-splunk-web/10.4/modular-inputs/set-up-streaming |
| inputs-conf-spec | https://help.splunk.com/en/splunk-enterprise/administer/admin-manual/10.4/configuration-file-reference/10.4.1-configuration-file-reference/inputs.conf |
| custominputs | https://dev.splunk.com/enterprise/docs/developapps/manageknowledge/custominputs |
| deploy-arch | https://dev.splunk.com/enterprise/docs/releaseapps/deploymentarchitecture |
| addon-install | https://help.splunk.com/en/supported-add-ons/about-the-splunk-supported-add-ons/installing-splunk-add-ons |
| cloud-private-apps | https://help.splunk.com/en/splunk-cloud-platform/administer/admin-manual/10.5.2605/manage-apps-and-add-ons-in-splunk-cloud-platform/manage-private-apps-on-your-splunk-cloud-platform-deployment |
| cloudready | https://dev.splunk.com/enterprise/docs/planapps/cloudready |
| cloudvetting | https://dev.splunk.com/enterprise/docs/releaseapps/cloudvetting |
| secret-dev | https://dev.splunk.com/enterprise/docs/developapps/manageknowledge/secretstorage |
| kvstore-dev | https://dev.splunk.com/enterprise/docs/developapps/manageknowledge/kvstore |
| gold | https://dev.splunk.com/enterprise/docs/planapps/splunk-add-on-gold-standard/add-on-pillars |
| ucc-trouble | https://splunk.github.io/addonfactory-ucc-generator/troubleshooting/ |
| solnlib-ckpt | https://splunk.github.io/addonfactory-solutions-library-python/modular_input/checkpointer/ |
| ai-catalog | https://dev.splunk.com/enterprise/reference/appinspect/appinspectcheck |
| ai-source | splunk-appinspect 4.4.1 source, `check_modular_inputs.py` |
| upstream-app-builder | Splunk agent skills, `skills/splunk-app-builder/references/ext-modular-inputs.md` (Apache-2.0, commit 0b73ff9): behaviour its authors confirmed on live instances |

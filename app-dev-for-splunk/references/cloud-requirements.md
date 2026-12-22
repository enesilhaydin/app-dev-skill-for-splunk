# Splunk Cloud requirements: vetting, allowed and prohibited content

Load this when the app must run on Splunk Cloud Platform or be published on Splunkbase (every Splunkbase submission is vetted for Cloud). It is the single list of what Cloud accepts, taken from Splunk's Cloud-ready guidelines, the Cloud vetting page and the AppInspect catalogue. An Enterprise-only private app may relax the Cloud-only rules, but writing to them costs little and keeps the app portable.

## Contents
1. How vetting works
2. Package and directory rules
3. app.conf and default.meta
4. Configuration files: allowed with constraints
5. Configuration files: never ship
6. Code rules
7. Network, secrets, file system
8. Things an app must never do
9. What AppInspect does not check
10. Verify
11. Sources

## 1. How vetting works

- **INFO** Cloud vetting is AppInspect run with a tag. Splunkbase submissions run the `cloud` tag; private apps uploaded to a stack run `private_victoria` or `private_classic` depending on the stack's Experience. One failure and the app cannot be installed. [src: cloudvetting] [src: ai-tags]
- **MUST** A private app's report must show 0 failures, 0 errors and 0 manual checks for self-service install; any manual check means a Splunk Support case. Package size limit for self-service is 128 MB, and static dependencies are not accepted. [src: cloud-private-apps]
- **INFO** The AppInspect API (appinspect.splunk.com) is what Splunk actually runs and includes more checks than the local CLI, which has no dynamic analysis. Pass the CLI, then confirm with the API before release. [src: ai-guide]
- **INFO** New checks arrive as `future_failure` (tag `future`) and become failures about three months later. Read `future_failure` results as a deadline, and list what is coming with `splunk-appinspect list checks --included-tags future`. [src: cloudvetting]
- **INFO** The live check list changes several times a year: `python3 scripts/appinspect_catalog.py --tag cloud` prints the current one. [src: ai-catalog]

## 2. Package and directory rules

| Rule | Detail | Check or source |
|---|---|---|
| Format | `.tgz`, `.tar.gz` or `.spl`; one top-level folder named after the app id | `check_that_splunk_app_package_does_not_contain_files_outside_of_app` |
| Modes | files 600 minimum (644 recommended, 755 only for directly executed scripts in `bin/`), directories 700 minimum, package readable | `check_for_bin_files`, `check_that_extracted_splunk_app_does_not_contain_files_with_invalid_permissions` |
| Never in the package | `local/`, `metadata/local.meta`, `users/`, hidden files and directories, `__MACOSX`, `.DS_Store`, `Thumbs.db`, `*.pyc`, `*.pyo`, nested archives, nested apps, symlinks leaving the app, file names with spaces | `check_that_local_does_not_exist`, `check_for_local_meta`, `check_for_nested_archives`, `check_symlink_outside_app`, `check_filenames_for_spaces` |
| `default/` | only permitted `.conf` files (sections 4 and 5) | [src: cloudready] |
| `default/data/models` | `.json` only | [src: cloudready] |
| `default/data/ui` | `.xml` and `.html` only; `nav/` holds only `default.xml` | `check_default_data_ui_file_allow_list` |
| `lookups/` | `.csv`, `.csv.gz`, `.csv.tgz`, `.kmz`, valid CSV; never `x` together with `x.default` | `check_lookups_allow_list`, `check_for_lookups_file_name` |
| `metadata/` | `default.meta` only | `check_metadata_allow_list` |
| `static/` | known asset types only (images, fonts, css, text, json, svg, woff2 and similar); reserved icon names `appIcon.png`, `appIcon_2x.png`, `appIconAlt.png`, `appIconAlt_2x.png`, `appLogo.png`, `appLogo_2x.png` | `check_static_directory_file_allow_list` |
| Platform | scripts and binaries for Linux x86_64; nothing Windows-specific | `check_that_app_contains_any_windows_specific_components` |

`scripts/package_app.py` produces an archive that satisfies the first three rows. A packaging-standard failure makes AppInspect skip every other check, so fix those first. [src: skill-tests]

## 3. app.conf and default.meta

- **MUST** `[id] name` and `[package] id` equal the folder name: letters, digits, `.`, `-`, `_`; no leading digit; no trailing dot; not the id of a built-in app. [src: cloudready] `check_for_valid_package_id`, `check_for_default_splunk_app`
- **MUST** `[id] version` equals `[launcher] version`, in `Major.Minor.Revision` form. `[install] build` is a positive integer; change both version and build on every release. [src: cloudready] `check_valid_version_number`, `check_version_is_valid_semver`
- **MUST** `[ui] label` is 5 to 80 characters; `[ui] is_visible` is 0 or 1; `[launcher] description` stays within 200 characters. `check_for_valid_ui_label`
- **MUST** `[install] is_configured` ships false; `state_change_requires_restart` is not enabled; `install_source_checksum` is never set. `check_that_setup_has_not_been_performed`, `check_state_change_requires_restart`, `check_no_install_source_checksum`
- **MUST** Private apps set `[package] check_for_updates = false`. `check_for_updates_disabled`
- **MUST** `metadata/default.meta` global stanza: write access names at least `sc_admin` (the `admin` role is not available to Cloud customers), never `*`; `export = none` unless everything is meant to be global. Export single object types on purpose. [src: cloudready] `check_meta_default_write_access`, `check_kos_are_accessible`

```ini
# metadata/default.meta
[]
access = read : [ * ], write : [ admin, sc_admin ]
export = none

[alert_actions]
export = system
```

Cloud-ready guidance per object type: `[savedsearches]` and `[html]` "strongly recommended" `none`; `[views]` usually `none`; `[nav/default]` `none`; `[commands]`, `[alert_actions]`, `[lookups]`, `[macros]`, `[props]`, `[transforms]`, `[eventtypes]`, `[tags]`, `[datamodels]`, `[collections]`, `[visualizations]`, `[restmap]`, `[searchbnf]` may be `system` when other apps need them. Apps that Enterprise Security should import use an id starting `TA-`, `SA-` or `DA-ESS-`; `Splunk_TA_`, `Splunk_SA_` and `Splunk_DA-ESS_` are reserved for Splunk. [src: cloudready]

## 4. Configuration files: allowed with constraints

All conf files must parse cleanly: no duplicate stanzas, no duplicate keys in a stanza, no whitespace after a continuation backslash. No `[default]` stanza except in `savedsearches.conf` and custom conf files. No value may point outside the app. [src: cloudready] `check_config_file_parsing_public`, `check_no_default_stanzas`, `check_manipulation_outside_of_app_container`

| File | Constraint |
|---|---|
| `alert_actions.conf` | `alert.execute.cmd` names a script or binary in `bin/`; `.path` pointer files prohibited |
| `authentication.conf` | role-mapping stanzas only; never map to `admin`, `splunk-system-role` or other system roles; SAML stanzas must keep `signedAssertion` |
| `authorize.conf` | no `[tokens_auth]`; no changes to built-in roles or capabilities; new roles must not hold `admin_all_objects` or `change_authentication`, must not import `admin`, `sc_admin`, `splunk-system-role`, `app-installer`, `index-manager`, `internal_ops_admin`, `internal_monitoring`; names carry an app prefix |
| `commands.conf` | each stanza has its script in `bin/` |
| `datamodels.conf` | `acceleration = false`; document how to enable it |
| `distsearch.conf` | `concerningReplicatedFileSize` below 50 MB |
| `indexes.conf` | only `homePath`, `coldPath`, `thawedPath`, `frozenTimePeriodInSecs`, `disabled`, `datatype`, `repFactor`; paths start with `$SPLUNK_DB`; lowercase names; no volumes; no built-in index stanzas. Safer still: do not ship it and document the index instead. |
| `inputs.conf` | prohibited stanzas: `[default]`, `[fifo://]`, `[fschange:]`, `[http]`, `[remote_queue:]`, `[splunktcp]`, `[splunktcptoken://]`, `[SSL]`, `[tcp://]`, `[udp://]`, every Windows input (`[WinEventLog://]`, `[perfmon://]`, `[admon://]`, `[powershell://]`, ...). `[batch://]` needs `move_policy = sinkhole` and a path under `$SPLUNK_HOME/var/spool/splunk/`. `[http://<name>]` must not carry a token. Scripted and modular inputs need their script in `bin/`, no `.path` pointers, and must not perform management tasks. |
| `macros.conf` | an index macro must not expand to `index=*` |
| `props.conf` | never redefine built-in sourcetypes; pretrained sourcetypes only get `TRANSFORMS-`/`SEDCMD-` that change host, source or sourcetype; no `lookup()` in `INGEST_EVAL`; sourcetype names without `<>?&#[]/` or `::` |
| `restmap.conf` | handlers in Python, script present in `bin/`, endpoint exposed through `web.conf` |
| `savedsearches.conf` | scheduled searches set `dispatch.earliest_time` and `dispatch.latest_time`; no real-time (`rt`) searches; at most 12 runs an hour, 5-minute minimum interval; no `index=*`; no `tscollect`; no `action.script`, no `action.populate_lookup` |
| `server.conf` | only `[shclustering] conf_replication_include.<custom_conf> = true` and `[diag] EXCLUDE-<class>` |
| `transforms.conf` | `external_cmd` starts with a script in `bin/`; `DEST_KEY` on pretrained sourcetypes limited to `MetaData:Host`, `MetaData:Source`, `MetaData:Sourcetype` |
| `web.conf` | only `[expose:<name>]` (keys `pattern`, `methods`) and `[endpoint:<name>]`, each referring to the app's own REST endpoint |
| `workflow_actions.conf` | `link.uri` uses https for external targets (`/`, `localhost` and `127.0.0.1` may be http) |
| `collections.conf`, `eventtypes.conf`, `fields.conf`, `tags.conf`, `searchbnf.conf`, `transactiontypes.conf`, `multikv.conf`, `visualizations.conf`, `metric_alerts.conf` | no extra constraints |

[src: cloudready] Custom conf files are allowed when each one has `reload.<name> = simple` (or `access_endpoints` / `http_get` / `http_post`) under `[triggers]` in app.conf and `conf_replication_include.<name> = true` in `default/server.conf`. `never` and `rest_endpoints` are rejected. `check_reload_trigger_for_all_custom_confs`, `check_reload_trigger_value`, `check_custom_conf_replication`

## 5. Configuration files: never ship

`audit.conf`, `bookmarks.conf`, `checklist.conf`, `crawl.conf`, `datatypesbnf.conf`, `default-mode.conf`, `deployment.conf`, `deploymentclient.conf`, `eventdiscoverer.conf`, `event_renderers.conf`, `federated.conf`, `global-banner.conf`, `health.conf`, `instance.cfg.conf`, `limits.conf`, `literals.conf`, `messages.conf`, `metric_rollups.conf`, `outputs.conf`, `passwords.conf`, `procmon-filters.conf`, `pubsub.conf`, `segmenters.conf`, `serverclass.conf`, `serverclass.seed.xml`, `setup.xml`, `source-classifier.conf`, `sourcetypes.conf`, `splunk-launch.conf`, `telemetry.conf`, `times.conf`, `ui-prefs.conf`, `ui-tour.conf`, `user-prefs.conf`, `user-seed.conf`, `viewstates.conf`, `wmi.conf`, `workload_policy.conf`, `workload_pools.conf`, `workload_rules.conf`. [src: cloudready]

The common thread: these change the instance, the deployment or other apps, which is the administrator's job. If the app "needs" one of them, it needs a documented admin step instead.

## 6. Code rules

- **MUST** Languages: Python, JavaScript, Bash/shell, Java, HTML, CSS. Data formats: JSON, XML. Scripts built for Linux x86_64. [src: cloudready]
- **MUST** Python 3, every extension point with `python.version = python3` and `python.required` ([python-runtime.md](python-runtime.md)). No `eval`, `execfile` or `__import__` on data; the guideline also lists `open` and `file`, which in practice means file access gets reviewed and must stay inside the paths in section 7. No `.pyc`/`.pyo`, no custom interpreter, no tampering with system Python objects. [src: cloudready]
- **MUST** No JavaScript run by Splunk's bundled Node.js (inputs, commands, alert actions); it is gone in Splunk 10 (`check_js_use_in_*`, `check_invoking_bundled_node`). [src: ai-catalog]
- **MUST** Dashboards: Simple XML `version="1.1"` or Dashboard Studio; no HTML dashboards, no iframes, no hotlinked Splunk Web files, no custom Mako templates, no CherryPy controllers, no telemetry. Web dependencies live under `appserver/`. [src: cloudready] [src: ai-catalog]
- **MUST** Everything reloadable: no component may require a restart. Long-running inputs must survive restarts through checkpoints. [src: cloudready]
- **SHOULD** Provide a setup page for anything a user must configure: Cloud users have no shell and cannot edit conf files. Document dependencies, install and post-install validation. Test performance; apps that degrade a stack can be rejected. [src: cloudvetting]

## 7. Network, secrets, file system

- **MUST** Outbound traffic only over HTTPS on TCP 443 with certificate verification. No UDP, no clear-text HTTP, no access to the instance metadata address `169.254.169.254`. Other ports need an ACS outbound-port rule owned by the customer. [src: cloudready] [src: cloud-outbound] `check_for_supported_tls`, `check_for_insecure_http_calls_in_python`, `check_for_python_udp_network_communications`
- **MUST** Reserved ports are off limits: 443 inbound, 8080, 8089, 8443, 9887, 9997. [src: cloudvetting]
- **MUST** Secrets only through the `storage/passwords` endpoint. Not in conf files, not in KV Store, not in logs, not in URLs, no other encryption scheme, no weak cryptography. [src: cloudready] [src: secret-dev]
- **MUST** User data leaves the stack for a third party only with the user's explicit consent, and the app documents every external service it calls. [src: cloudvetting] [src: splunkbase-std]

| Access | Paths |
|---|---|
| Read-only | `$SPLUNK_HOME`, except no access at all to `$SPLUNK_HOME/etc/{passwd,opasswd,auth,users}` and to user-level conf files (use the REST API) |
| Write | `$SPLUNK_HOME/var/log/splunk/<app>.log`, `$SPLUNK_HOME/var/log/splunk/<app>/<name>.log`, the app's own `local/` and `lookups/` |
| Read and write, shared and restricted | `/tmp`, `$SPLUNK_HOME/var/run` for Splunk artefacts; modular input checkpoint directory |
| Read-only, no guarantee of contents | OS binary and library directories |

[src: cloudready] [src: cloudvetting]

## 8. Things an app must never do

No privilege elevation (`sudo`, `su`, `useradd`, `groupadd`), no reverse shells, no destructive shell commands, no manipulation of the operating system, of Splunk's own processes or of processes started by other apps, no reading of system files such as `/etc/shadow`, no monitoring of the Cloud infrastructure, no file management through the user interface, no restart of the platform, no self-update of scripts, executables or libraries, no deserialisation of untrusted data, no XSS or remote code execution paths. [src: cloudvetting] [src: cloudready] `check_destructive_commands`, `check_for_root_privilege_escalation`

## 9. What AppInspect does not check

Run on 2026-12-21: a deliberately broken app was put through the AppInspect 4.4.1 CLI with the `cloud` tag. It failed 16 checks, and it passed silently on all of the following, each of which is either a Cloud-ready rule or a live defect. Review them by hand; `scripts/lint_app.py` flags them. [src: skill-tests]

| Not reported by the CLI | lint rule |
|---|---|
| Clear-text `password` / `api_key` values in a conf file | SEC001 |
| REST endpoint with `requireAuthentication = false`, without `capability`, or with `passSystemAuth = true` | SEC013 |
| `eval()`, `pickle.loads()`, `subprocess(..., shell=True)`, `os.system()` with dynamic input | SEC004, SEC005 |
| Session key passed to a logger | SEC008 |
| `index=*` in a shipped search | EXT065 |
| Search command name containing `_` (can never be invoked) | EXT010 |
| `export = SYSTEM` (silently ignored) | META002 |
| `inputs.conf.spec` stanza without `://<name>` (input type never registers) | EXT040 |
| Dashboard token with `|n` in an HTML panel, free-text token spliced into SPL, `<iframe>` in a dashboard | SEC012, UI005 |
| JavaScript assigning location data to `innerHTML`, `eval()` | SEC011 |
| Code that acts with `system_authtoken` for any caller; a traceback returned in a REST response | SEC013, SEC021 |
| `conf_replication_include.<Splunk conf>` (the server.conf check accepts any `conf_replication_include.*`) and `reload.passwords` (allow-listed by the trigger check) | CONF004 (warning); none |

The reverse also happens: a check can warn where nothing is wrong. `check_for_insecure_http_calls_in_python` warns when a call it takes for an HTTP function has a string argument that does not start with `https`; in an audited app it took the dictionary lookup `first.get("results", [])` for `requests.get` and produced dozens of such warnings. Read a sample of each warning group before counting it. [src: skill-tests] [src: appinspect-src]

Also: when a packaging-standard check fails (one `.DS_Store` is enough), the CLI reports only that and skips the other 236 checks, so a first run can look almost clean while hiding everything else.

## 10. Verify

```bash
python3 scripts/lint_app.py <app_dir>                           # Cloud rules are the default target
python3 scripts/package_app.py <app_dir> -o dist
splunk-appinspect inspect dist/<id>-<version>.tgz --mode precert --included-tags cloud
splunk-appinspect inspect dist/<id>-<version>.tgz --mode precert --included-tags private_victoria
splunk-appinspect inspect dist/<id>-<version>.tgz --mode precert --included-tags future   # what will fail next
```

Then submit the same package to the AppInspect API ([testing-and-ci.md](testing-and-ci.md)) and read the report for failures, errors and manual checks.

## 11. Sources

| Tag | Source |
|---|---|
| cloudready | https://dev.splunk.com/enterprise/docs/planapps/cloudready (Cloud-ready app guidelines, revision 1.1) |
| cloudvetting | https://dev.splunk.com/enterprise/docs/releaseapps/cloudvetting |
| ai-guide | https://dev.splunk.com/enterprise/docs/developapps/testvalidate/appinspect |
| ai-tags | https://dev.splunk.com/enterprise/reference/appinspect/appinspecttagreference |
| ai-catalog | https://dev.splunk.com/enterprise/reference/appinspect/appinspectcheck |
| cloud-private-apps | https://help.splunk.com/en/splunk-cloud-platform/administer/admin-manual/10.5.2605/manage-apps-and-add-ons-in-splunk-cloud-platform/manage-private-apps-on-your-splunk-cloud-platform-deployment |
| cloud-outbound | Admin Config Service manual, "Configure outbound ports" (help.splunk.com, Splunk Cloud Platform) |
| secret-dev | https://dev.splunk.com/enterprise/docs/developapps/manageknowledge/secretstorage |
| splunkbase-std | https://dev.splunk.com/enterprise/docs/releaseapps/splunkbase/approvalcriteria |
| skill-tests | Test runs made while writing this skill (2026-12-21): AppInspect CLI 4.4.1 against a scaffolded app and a deliberately broken copy; 2026-12-22: the same CLI against a real add-on during an audit |
| appinspect-src | Source of `splunk-appinspect` 4.4.1 as unpacked from the PyPI package: `default_checks/check_app_configuration_file.py` (`check_for_trigger_stanza` and its allow-list), `check_server_configuration_file.py`, `check_security.py` |

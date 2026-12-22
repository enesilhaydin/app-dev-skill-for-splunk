# Rules: the short list

The rules of Splunk app development on one page, by strength. Load this for a review, for a quick answer to "is this allowed", or as the final check before a release. Each rule names what enforces it and the file that explains it; this page deliberately gives no detail.

## How to read it

| Level | Meaning |
|---|---|
| **MUST** | Breaks the app, fails vetting, loses data or opens a hole when ignored |
| **MUST NOT** | The same, stated as a prohibition |
| **SHOULD** | Best practice: skip only with a reason you can write down |
| **NICE** | Worth doing when the app is meant to last |

"Enforced by" lists what detects a violation: a rule id of `scripts/lint_app.py` (`PKG`, `APP`, `META`, `CONF`, `EXT`, `UI`, `SEC`, and `REL` for the comparison with a previous release), an AppInspect check (`check_...`), or **review** when nothing automatic does. Many rules that matter most are review-only, which is why a clean AppInspect report is not the end of the work.

Check names are from AppInspect 4.4.1; the live list comes from `python3 scripts/appinspect_catalog.py --grep <word>`.

## 1. Package and layout

| Level | Rule | Enforced by | Detail |
|---|---|---|---|
| MUST | One top-level folder, named exactly like `[package] id`; archive is `.tgz`, `.tar.gz` or `.spl` | APP001, `check_for_valid_package_id` | packaging-and-release.md |
| MUST | `default/app.conf` exists; shipped settings live in `default/`, permissions in `metadata/default.meta` | PKG001, META001 | app-structure.md |
| MUST NOT | Ship `local/`, `metadata/local.meta`, `users/` | PKG002, PKG003, PKG016, `check_that_local_does_not_exist`, `check_for_local_meta` | app-structure.md |
| MUST NOT | Ship hidden files, `__MACOSX`, `__pycache__`, `.pyc`, nested archives, symlinks leaving the app, merge-conflict markers | PKG004, PKG005, PKG013, PKG018, `check_for_compiled_python`, `check_for_nested_archives`, `check_symlink_outside_app` | packaging-and-release.md |
| MUST | Files 644, directories 755, execute bit only under `bin/` | PKG006, `check_for_bin_files` | packaging-and-release.md |
| MUST | Each file type in its place: lookups in `lookups/` (CSV, KMZ), one `nav/default.xml`, only `.meta` in `metadata/`, no spaces in file names | PKG007, PKG009, PKG010, PKG011 | app-structure.md |
| MUST NOT | Use `setup.xml`, HTML dashboards, CherryPy controllers, Node.js scripts | PKG012, UI008, UI010, EXT013, `check_setup_xml`, `check_html_dashboards`, `check_cherrypy_controllers` | setup-pages.md, dashboards-and-ui.md |
| MUST NOT | Name a script in `bin/` like a standard-library module (`json.py`, `logging.py`, `queue.py` ...) | PKG019, `check_prohibited_python_filenames` | python-runtime.md |
| MUST | Build the archive with `scripts/package_app.py` (or check every point above yourself) | review | packaging-and-release.md |
| SHOULD | README at the root; `static/appIcon.png` 36 x 36 and `appIcon_2x.png` 72 x 72 | PKG008, PKG015 | packaging-and-release.md |
| SHOULD | Prefix everything that is global with the app id: saved searches, macros, lookups, collections, roles, capabilities, REST paths, input schemes, commands, conf files | CONF007, EXT014, EXT042 | app-structure.md |

## 2. app.conf and metadata

| Level | Rule | Enforced by | Detail |
|---|---|---|---|
| MUST | `[package] id`, `[id] name` and `version`, `[launcher] version`, `description`, `author`, `[ui] label` (5 to 80 characters), `[install] build` | APP001 to APP006, `check_for_valid_ui_label` | app-structure.md |
| MUST | Version is `Major.Minor.Revision`, identical in `[id]` and `[launcher]` (and in `app.manifest`) | `check_valid_version_number`, `check_version_is_valid_semver` | packaging-and-release.md |
| MUST | Raise `version` and `build` with every release | review | packaging-and-release.md |
| MUST | Ship unconfigured: `[install] is_configured = false` | `check_that_setup_has_not_been_performed` | setup-pages.md |
| MUST | Every custom conf file has `README/<name>.conf.spec`, `[triggers] reload.<name> = simple`, and for search head clusters `conf_replication_include.<name> = true` in `default/server.conf` | APP007, APP008, APP011, `check_reload_trigger_for_all_custom_confs` | app-structure.md |
| MUST | `default.meta` starts with `[]`: `access = read : [ * ], write : [ admin, sc_admin ]` and `export = none`; export single object types that other apps need | META001, META003, META005, `check_meta_default_write_access` | app-structure.md |
| MUST | `export` is lowercase `system` or `none`; anything else is silently ignored | META002 (AppInspect does not flag it) | app-structure.md |
| MUST NOT | Give write access to `*`, or export saved searches globally | META004, review | security.md |
| MUST NOT | Reuse the id of a built-in app | APP009 | app-structure.md |
| NICE | `app.manifest` (required once the app declares dependencies) | `check_that_app_passes_slim_validation_for_appinspect` | packaging-and-release.md |

## 3. Configuration files

| Level | Rule | Enforced by | Detail |
|---|---|---|---|
| MUST NOT | Put a `[default]` stanza or settings above the first stanza into a standard conf file: it changes other apps | CONF002, `check_no_default_stanzas` | app-structure.md |
| MUST NOT | Use absolute paths or paths leaving the app in conf files | CONF003, `check_manipulation_outside_of_app_container` | cloud-requirements.md |
| MUST | An app's `server.conf` holds only `[shclustering] conf_replication_include.*` and `[diag]`; its `web.conf` only `[expose:*]` and `[endpoint:*]` | CONF004, CONF005, `check_web_conf` | cloud-requirements.md |
| MUST NOT | Ship `passwords.conf`, tokens, `user-seed.conf`, `[tokens_auth]`, HEC tokens | SEC001, CONF006, EXT044, `check_passwords_conf_deny_list`, `check_inputs_conf_for_http_inputs` | security.md |
| MUST NOT | Change built-in roles, capabilities, indexes, sourcetypes or other apps' objects | `check_authorize_conf_capability_not_modified`, `check_validate_default_indexes_not_modified`, review | security.md |
| MUST | Data model acceleration, scheduled searches that cost resources and inputs ship disabled | CONF010, EXT047, EXT062, `check_for_datamodel_acceleration` | deployment-topology.md |
| SHOULD | Leave index creation to the administrator; when an app ships `indexes.conf`, lowercase names and `$SPLUNK_DB` paths only | CONF008, `check_lower_cased_index_names`, `check_indexes_conf_only_uses_splunk_db_variable` | data-onboarding.md |
| SHOULD | Never name an index in searches: use a macro the administrator sets | EXT065 | knowledge-objects.md |
| MUST | Sourcetype names without `<>?&#[]/` or `::`; `LINE_BREAKER` together with `SHOULD_LINEMERGE = false`; explicit timestamp settings | CONF012, CONF013 | data-onboarding.md |
| MUST NOT | Match files with a loose `[source::...]` pattern that also fits other apps' data; combine `INDEXED_EXTRACTIONS` with search-time extraction (set `KV_MODE = none`) | CONF014 | data-onboarding.md |
| SHOULD | `conf_replication_include` names only the app's own custom conf files, not Splunk's (`app`, `props` ...); `[triggers]` likewise, with `reload.passwords` as the one accepted exception | CONF004, APP007 (AppInspect accepts any `conf_replication_include.*`; `check_for_trigger_stanza` fails a Splunk conf only when its type is exported) | app-structure.md |
| SHOULD | Every setting in the app's own conf files is read somewhere; remove the ones that are not | CONF018 (lead), review | app-audit.md |
| SHOULD | `sort 0` where every row must survive: `sort` without a count keeps 10,000 results | EXT082 | knowledge-objects.md |
| SHOULD | Take the splunkd address from what Splunk passes to the script, never from a literal `https://127.0.0.1:8089` | EXT083 | rest-endpoints.md |
| SHOULD | Release notes name every scheduled search whose shipped state changed and every lookup file whose content changed | REL003 (with `--previous`) | packaging-and-release.md |
| SHOULD | The navigation links only to views the app ships or the Search app shares | UI013 | dashboards-and-ui.md |
| MUST NOT | Ship `authentication.conf` with anything but role mappings; define observability (`o11y_`) roles or capabilities; set `grantableRoles` on a built-in role; use `unarchive_cmd` in `props.conf`; set `install_source_checksum` in `app.conf` | CONF006, CONF015, CONF016, APP006 | cloud-requirements.md |
| MUST NOT | Ship a transform that drops events (`nullQueue`) or rewrites index, host, source or sourcetype, unless that is the app's stated purpose and it is bound to the app's own data | CONF017 | data-onboarding.md |
| MUST | `sslVersions` settings name only `tls1.2` and `tls1.3` | SEC002, `check_for_outdated_ssl_tls` | security.md |
| SHOULD | Run `splunk btool check` and `btool <conf> list --debug` on an instance | review | debugging.md |

## 4. Python code and dependencies

| Level | Rule | Enforced by | Detail |
|---|---|---|---|
| MUST | Every Python extension point sets `python.required = <tested versions>` and `python.version = python3` | EXT001, EXT002, `check_commands_conf_python_required`, `check_script_restmap_conf_python_required`, `check_modular_inputs_python_required` | python-runtime.md |
| MUST | Vendor every dependency into `bin/lib` (or `lib/`) and put it on `sys.path` before importing; Splunk does not provide `splunklib` | EXT075 | python-runtime.md |
| MUST | Match the SDK to the interpreter: `splunk-sdk` 3.x needs Python 3.13 or later, 2.1.x for Python 3.9 | `check_python_sdk_version`, review | python-runtime.md |
| MUST NOT | Read or write inside another app's directory (`etc/apps/<other_app>/...`); use its exported objects or REST and declare the dependency | EXT080, review | app-structure.md |
| MUST NOT | Bundle a Log4j 2 vulnerable to Log4Shell; know what every bundled jar contains | SEC020, AppInspect, review | security-testing.md |
| MUST NOT | Rely on a shebang, a system Python, system packages, or `pip install` at run time | EXT071, `check_for_custom_python_interpreters` | python-runtime.md |
| MUST NOT | Unset `LD_LIBRARY_PATH`; import debuggers or profilers in shipped code; `print()` diagnostics from a modular input | EXT072, EXT073, EXT074 | python-runtime.md, inputs.md |
| MUST | Code parses on every Python version listed in `python.required` | EXT070 | testing-and-ci.md |
| MUST | Log with the `logging` module to `$SPLUNK_HOME/var/log/splunk/<app>.log`, with rotation | review | debugging.md |
| SHOULD | Pure-Python dependencies; for compiled ones ship every target platform and keep the build recipe | PKG017, `check_idx_binary_compatibility` | python-runtime.md |
| SHOULD | Timeouts on every network call, bounded retries, clean shutdown on SIGTERM | review | inputs.md |

## 5. Inputs

| Level | Rule | Enforced by | Detail |
|---|---|---|---|
| MUST | Modular input: `README/inputs.conf.spec` with `[<scheme>://<name>]`, script `bin/<scheme>.py`, scheme stanza with the Python keys in `default/inputs.conf` | EXT040, EXT041, EXT048, `check_inputs_conf_spec_stanzas_has_python_version_property` | inputs.md |
| MUST | Checkpoint progress atomically and resume from it: no duplicates and no gaps after a restart | review | inputs.md |
| MUST | Read credentials from `storage/passwords` at run time with the session key Splunk passes in | review | inputs.md, security.md |
| MUST | Ship inputs disabled; the administrator enables them where they should run | EXT047 | deployment-topology.md |
| MUST | Decide where the input runs: on a search head cluster and on Cloud Victoria it starts on every search head unless prevented | review | deployment-topology.md |
| MUST NOT | Ship network listeners (`tcp`, `udp`, `splunktcp`, `[http]`), Windows-only inputs or HEC tokens in an app for Splunk Cloud | EXT043, EXT044 | cloud-requirements.md |
| SHOULD | Intervals of a minute or more; set `sourcetype`; leave `index` to the administrator | EXT046 | inputs.md |

## 6. Custom search commands

| Level | Rule | Enforced by | Detail |
|---|---|---|---|
| MUST | Command names are letters and digits only: a name with `_` or `-` can never be invoked | EXT010 (AppInspect does not flag it) | search-commands.md |
| MUST | `chunked = true` with `splunklib.searchcommands`; `filename` exists in `bin/` | EXT011, EXT012 | search-commands.md |
| MUST | `is_risky = true` for a command that writes, deletes, sends or executes | SEC015 | security.md |
| MUST | Pick the right base class: streaming commands may run on indexers, where the search head's files, KV Store and credentials do not exist | review | search-commands.md |
| SHOULD | `searchbnf.conf` entry; restrict by role where the command is sensitive | review | search-commands.md |

## 7. REST endpoints

| Level | Rule | Enforced by | Detail |
|---|---|---|---|
| MUST | A capability on every endpoint: custom REST endpoints are open to every role by default | SEC013 (AppInspect does not flag it) | rest-endpoints.md |
| MUST NOT | `requireAuthentication = false`; `passSystemAuth = true` without explicit checks in code | SEC013 | security.md |
| MUST NOT | Act with `system_authtoken` when the caller's session token would do; never before checking the caller's capability | SEC013, review | rest-endpoints.md |
| MUST NOT | Send a stored secret to a destination taken from the request ("test connection" with the saved token and the caller's URL) | review | setup-pages.md |
| MUST NOT | Let an action that changes state answer to GET; check the method per action in the handler and list methods per endpoint in `web.conf` | review | rest-endpoints.md |
| MUST NOT | Return tracebacks, upstream response bodies or exception texts to the client | SEC021 (lead), review | rest-endpoints.md |
| MUST | `scripttype = persist` needs `script = <file>.py` and `handler`; an `[admin_external:...]` handler must be listed in the `members` of an `[admin:...]` stanza | EXT020, EXT021, EXT023 | rest-endpoints.md |
| MUST | Capabilities go on `[admin:...]`; under `[admin_external:...]` they are ignored | review | rest-endpoints.md |
| MUST | Every member of an `[admin:...]` stanza has its `[admin_external:...]` stanza and carries the app id in its name; no leftover stanzas from a template | EXT025 | rest-endpoints.md |
| SHOULD | Turn on `passHttpHeaders` and `passHttpCookies` only when the handler reads them | SEC013 | rest-endpoints.md |
| MUST | Expose to the browser through `web.conf [expose:...]`, with the narrowest pattern and only the methods used | EXT024, SEC013 | rest-endpoints.md |
| MUST | Act with the caller's session; validate every parameter; check ownership of the object addressed | review | security.md |
| MUST NOT | Change state on GET | review | security-testing.md |

## 8. Alert actions

| Level | Rule | Enforced by | Detail |
|---|---|---|---|
| MUST | `alert_actions.conf` stanza with `is_custom = 1`, `payload_format = json`, Python keys; `default/data/ui/alerts/<name>.html`; `README/alert_actions.conf.spec` and `savedsearches.conf.spec` | EXT031, EXT032, EXT033, `check_for_payload_format` | alert-actions.md |
| MUST NOT | `alert.execute.cmd` pointing at a `.path` file; the legacy script action | EXT030, `check_for_run_script_alert_action` | alert-actions.md |
| MUST | Validate every parameter: anyone who can edit a saved search can set them | review | alert-actions.md |
| MUST | Export the action (`[alert_actions/<name>] export = system`) if alerts outside the app should use it | review | alert-actions.md |

## 9. Searches and knowledge objects

| Level | Rule | Enforced by | Detail |
|---|---|---|---|
| MUST | Scheduled searches have `dispatch.earliest_time` and `dispatch.latest_time` (a search that starts with a generating command such as `| inputlookup` is exempt), and a five-field cron | EXT060, EXT061, `check_for_sched_saved_searches_earliest_time`, `check_for_sched_saved_searches_latest_time` | knowledge-objects.md |
| MUST NOT | Use removed or deprecated commands and endpoints: `findtypes`, `crawl`, `input`, `apps/appinstall` | EXT067, EXT076 | knowledge-objects.md |
| MUST NOT | Real-time searches; `action.populate_lookup`; `index=*` | EXT063, EXT064, EXT065, `check_for_real_time_saved_searches_for_cloud`, `check_for_saved_searches_populate_lookup` | knowledge-objects.md |
| SHOULD | Spread schedules (not everything at minute 0), keep time ranges tight, prefer `stats` and `tstats` over `join`, `transaction`, `append` | EXT066, `check_for_gratuitous_cron_scheduling` | knowledge-objects.md |
| SHOULD | Alert throttling settings agree with each other and with the search; report acceleration (`auto_summarize`) ships switched off; `summariesonly=true` only against a model the app documents as accelerated | EXT069, EXT079, review | knowledge-objects.md |
| MUST | Search-time extractions unless there is a measured reason for index-time; index-time settings go to the tier that parses | review | data-onboarding.md |
| SHOULD | Map data to CIM with event types, tags, aliases and calculated fields; validate with pytest-splunk-addon | review | data-onboarding.md, testing-and-ci.md |
| MUST | Every lookup file has a definition, and every definition a file or collection | EXT050, EXT052, EXT053 | knowledge-objects.md |

## 10. Dashboards and UI

| Level | Rule | Enforced by | Detail |
|---|---|---|---|
| MUST | Simple XML root has `version="1.1"`; XML and JSON are well-formed; ids use letters, digits, underscores | UI001, UI002, UI006, UI009, `check_simplexml_standards_version` | dashboards-and-ui.md |
| MUST | Every search has a time range; no real-time dashboard searches | UI007, `check_for_earliest_time_and_latest_time_elements_in_dashboard_xml` | dashboards-and-ui.md |
| MUST | Tokens that reach SPL are quoted with `|s`; tokens that reach HTML are escaped (default or `|h`); URLs use `|u` | SEC012 | dashboards-and-ui.md, security.md |
| MUST NOT | `|n` on anything a user or an event can influence; `<iframe>`; scripts, inline handlers or `javascript:` URLs in HTML panels | SEC012, UI005 | security.md |
| MUST NOT | Load scripts, styles or fonts from other origins; write data into the DOM with `innerHTML`, `.html()`, `eval` | SEC011 | security.md |
| MUST | Static files referenced by a view exist, with the exact case | UI004 | dashboards-and-ui.md |
| MUST NOT | Use Simple XML that newer versions dropped: `<list>`, `<searchString>`, `<searchTemplate>`, `<populatingSearch>`, `<seed>`, row `grouping`, `<module>`, `displayRowNumbers`, `refresh.auto.interval`, `headerview`, `d3chartview` | UI011 and the AppInspect "deprecated features" checks | dashboards-and-ui.md |
| SHOULD | Base searches and post-processing instead of one search per panel; a navigation file with a default view | PKG020 | dashboards-and-ui.md |
| MUST | Dashboard Studio definitions: every `$eval:..$` and `$condition:..$` resolves; visibility lists use condition keys; expressions are JSONata (`=`, `$isSet($tok$)`); no input item with an empty value; every data source, input, layout and tab reference points to something that exists | UI012 | dashboards-and-ui.md |
| MUST | Every `visualizations.conf` stanza has its built folder under `appserver/static/visualizations/` | EXT078 | dashboards-and-ui.md |

## 11. KV Store, lookups, state

| Level | Rule | Enforced by | Detail |
|---|---|---|---|
| MUST | Collections are declared in `collections.conf` (field type `bool`, not `boolean`), with an ACL stanza `[collections/<name>]` in `default.meta` | CONF009, SEC014 | kvstore.md |
| MUST | State that must exist on every search head is stored through REST-backed storage (conf, KV Store, `storage/passwords`), never in local files | review | deployment-topology.md |
| MUST NOT | Store secrets in KV Store, lookups, checkpoints or conf files | SEC001, review | security.md |
| MUST | Do not rename collections, stanzas, credential realms or saved searches between releases; an upgrade keeps `local/` and data | review | packaging-and-release.md |

## 12. Secrets

| Level | Rule | Enforced by | Detail |
|---|---|---|---|
| MUST | Secrets exist in one place: `storage/passwords`, written by the setup page or handler, read at run time | SEC001, `check_that_local_passwords_conf_does_not_exist` | security.md |
| MUST NOT | Put a secret into source, conf, default values, URLs, command lines, SPL, logs, events, KV Store, lookups, checkpoints, error messages or the browser | SEC001, SEC008, `check_for_sensitive_info_in_url`, `check_hostnames_and_ips` | security.md |
| MUST NOT | Grant `list_storage_passwords` or `admin_all_objects` to a general role | SEC014 | security.md |
| MUST | The browser may write a secret, never read it back | review | setup-pages.md |
| MUST | A leaked secret is rotated; the release notes say so | review | security-testing.md |

## 13. Security: never

| Level | Rule | Enforced by | Detail |
|---|---|---|---|
| MUST NOT | Disable TLS verification, fall back to HTTP, or talk clear-text HTTP | SEC002, SEC003, `check_for_supported_tls`, `check_for_insecure_http_calls_in_python` | security.md |
| MUST NOT | Ship a setting that switches TLS verification off by default (`ssl_verify = 0` in `default/`), or silence the warning with `urllib3.disable_warnings()` | SEC002 | security.md |
| MUST NOT | Build a shell command, a path, an SPL string, an XML document or HTML from input without validation and the right quoting | SEC004, SEC007, SEC012, review | security.md |
| MUST NOT | `eval`, `exec`, `pickle`, `jsonpickle`, `yaml.load`, `marshal` on data | SEC005 (AppInspect CLI does not flag it) | security.md |
| MUST NOT | Read or write outside the app directory, `var/log/splunk` and the checkpoint directory | SEC007, `check_manipulation_outside_of_app_container` | cloud-requirements.md |
| MUST NOT | `sudo`, `su`, user management, reverse shells, destructive commands, UDP, the instance metadata address `169.254.169.254` | SEC010, `check_for_root_privilege_escalation`, `check_destructive_commands`, `check_for_python_udp_network_communications` | cloud-requirements.md |
| MUST NOT | Run a search or an action with more rights than the caller has, on the caller's behalf | SEC013, SEC017, review | security.md |
| MUST NOT | Write your own SPL denylist, or switch off the risky-command safeguard | review | security.md |
| MUST NOT | Download and run code, update itself, or send data anywhere the documentation does not name | review | security.md |
| MUST NOT | Log session keys, authorization headers, request bodies, full configuration objects | SEC008 (AppInspect does not flag it) | security.md |
| MUST | Fetch only URLs from an allowlist when a user can influence the target | review | security.md |
| MUST | Keep bundled libraries free of known vulnerabilities at each release | SEC019, `check_python_sdk_version`, `check_for_vulnerable_javascript_library_usage` | security-testing.md |

## 14. Splunk Cloud

| Level | Rule | Enforced by | Detail |
|---|---|---|---|
| MUST | AppInspect with the destination's tag (`cloud`, `private_victoria`, `private_classic`): no failures, no errors, for private apps no manual checks | AppInspect | cloud-requirements.md |
| MUST | Outbound traffic is HTTPS on port 443 only; no inbound listeners | `check_for_supported_tls`, review | cloud-requirements.md |
| MUST | Linux x86_64, no shell access, no restart on demand, no files outside the app; everything installable from the package alone | review | cloud-requirements.md |
| MUST | Private app package at most 128 MB, no static dependencies | AppInspect | packaging-and-release.md |
| MUST | Treat `future` failures as deadlines | `--included-tags future` | testing-and-ci.md |

## 15. Testing and release

| Level | Rule | Enforced by | Detail |
|---|---|---|---|
| MUST | `lint_app.py` clean, unit tests pass, package built by `package_app.py`, AppInspect CLI and API clean | CI | testing-and-ci.md |
| MUST | Install the package on a clean instance of the oldest and newest supported version and exercise every extension point with real data, as admin and as an ordinary user | review | testing-and-ci.md |
| MUST | Upgrade test from the previous release | review | testing-and-ci.md |
| MUST | Compare with the previous package: nothing users rely on disappears without notice, and version and build both increase (`lint_app.py --previous <old package>`) | REL001, REL002 | packaging-and-release.md |
| MUST | Security review for every release that changes code, endpoints, input-driven dashboards or permissions | review | security-testing.md |
| MUST NOT | Test against production, or with real credentials | review | testing-and-ci.md |
| MUST NOT | Claim something works because AppInspect passed or a script printed its scheme | review | testing-and-ci.md |

## 16. Nice to have

- A CHANGELOG and release notes that say what the administrator must do.
- A troubleshooting section in the README with the searches to run (`index=_internal source=*<app>*`), the log file names and the common error messages.
- A health or status view in the app: last successful collection, error counts, configuration state.
- Sample events and a `pytest-splunk-addon` suite, so that field extractions are tested and not assumed.
- `[diag]` exclusions for files that must not end up in a diagnostics bundle.
- Reproducible packages (`SOURCE_DATE_EPOCH`), checksums and a dependency inventory published with each release.
- Dashboards that work in dark theme and with a non-admin role; no hard-coded colours in custom CSS.
- A documented uninstall: what to delete (indexes, collections, credentials, roles) once the app is removed.
- An unpinned AppInspect job on a schedule, to see new checks before they become failures.

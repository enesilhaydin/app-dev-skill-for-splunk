# Debugging: where Splunk hides the error

Load this when something an app defines does not appear, does not run or shows nothing. Splunk skips what it cannot load and rarely says so in the UI, so the method is always the same: find the log that holds the real error, then reproduce outside Splunk.

## Contents
1. Method
2. Where each kind of error lands
3. Reload tiers: what picks up which change
4. Effective configuration: `btool`
5. Asking splunkd what it loaded
6. Symptom tables
7. Searching the internal logs
8. When to stop and ask
9. Sources

## 1. Method

1. Confirm the app is installed and enabled, and that the change was reloaded at the right tier (section 3). Most "it does nothing" reports end here.
2. Check the effective configuration with `btool` (section 4): a typo in a stanza name or key is ignored without a message.
3. Read the log that covers the component (section 2), limited to the time since the last restart.
4. Run the script by hand with Splunk's interpreter to get the traceback Splunk swallowed.
5. Change one thing, reload at the right tier, test again.

Do not start by rewriting code. A blank panel is far more often a missing export, a stanza header or a cache than a logic bug.

## 2. Where each kind of error lands

| Component | Real error is in |
|---|---|
| Modular or scripted input: script crash, stderr output | `$SPLUNK_HOME/var/log/splunk/splunkd.log` (`ExecProcessor`, `ModularInputs`), and `python.log` |
| Modular input scheme never registered | `splunkd.log` at start-up (`SpecFiles`), often nothing at all |
| Search command: Python exception | `python.log`, and the job's messages |
| Search command: protocol failure, crash at import | `$SPLUNK_HOME/var/run/splunk/dispatch/<sid>/search.log` |
| REST handler, `scripttype = persist` | `splunkd.log`, tag `PersistentScript` |
| REST handler, `scripttype = python` | `python.log` |
| Alert action | `splunkd.log` (`sendmodalert`) and the scheduler's logs; verify on your version, the location is not documented |
| Dashboard or visualization JavaScript | Browser console only |
| Splunk Web (views, navigation, static files) | `web_service.log` |
| Conf syntax and precedence | `splunk btool check`, `splunk btool <conf> list --debug` |
| Who called which endpoint | `splunkd_access.log` (management port), `splunkd_ui_access.log` (Splunk Web) |
| The app's own messages | `$SPLUNK_HOME/var/log/splunk/<app_id>.log` if the app logs as [python-runtime.md](python-runtime.md) section 6 describes |

[src: upstream-app-builder] [src: mi-logging] All of these files are indexed into `_internal`, so on Splunk Cloud, where there is no shell, search them instead (section 7).

## 3. Reload tiers

Use the lightest tier that picks up the change.

| Tier | How | Picks up |
|---|---|---|
| Asset cache bump | `http://<host>:8000/<locale>/_bump` | Changed JS, CSS, images |
| Refresh | Open `http://<host>:8000/<locale>/debug/refresh` in a browser and click Refresh | Views, navigation, most conf values in existing stanzas |
| Endpoint reload | `POST https://<host>:8089/services/apps/local/<app>/_reload`, or `POST /services/configs/conf-<name>/_reload`, or `POST /services/data/ui/views/_reload` | One conf file or one app; new `restmap.conf` stanzas of an app Splunk already knows |
| Restart | `$SPLUNK_HOME/bin/splunk restart` | New app directory, new modular input scheme, new search command, new or changed Python for inputs and commands, alert action definitions, `app.conf` edits made by hand |

- **INFO** `debug/refresh` needs the browser: it asks for confirmation, and a script that only requests the URL changes nothing. From a terminal use the `_reload` endpoints. [src: upstream-app-builder]
- **INFO** While developing, keep Splunk from caching static files with `cacheEntriesLimit = 0` and `cacheBytesLimit = 0` under `[settings]` in `$SPLUNK_HOME/etc/system/local/web.conf`. Never ship that: an app's `web.conf` may not contain `[settings]`. [src: assetcaching] [src: cloudready]
- **INFO** Browsers cache app assets per `[install] build`. After a release, a stale UI usually means `build` was not incremented. [src: app-conf-spec]

## 4. Effective configuration: `btool`

```bash
cd $SPLUNK_HOME/bin
./splunk btool check                                   # typos: unknown stanzas and keys against the .spec files
./splunk btool inputs list --debug --app=acme_widget   # merged values, each with the file it came from
./splunk btool commands list acmewidgetscore --debug
./splunk btool restmap list --debug | grep acme_widget
./splunk btool props list acme:widget:events --debug
./splunk btool app list --debug --app=acme_widget
```

- **INFO** `btool` reads files on disk, not what splunkd holds in memory, and it does not show run-time behaviour (for example what a search command negotiates over the protocol). It is unsupported tooling, but it is the fastest way to see which of `default/`, `local/` or another app wins. [src: btool]
- **INFO** `local/` beats `default/` inside an app; system `local` beats apps for global settings; user directories beat app directories for search-time objects. A value you changed in `default/` and cannot see is usually overridden in `local/`. [src: file-prec]
- **MUST** Custom conf files need a `README/<name>.conf.spec`, or `btool check` reports every key in them as invalid.

## 5. Asking splunkd what it loaded

Authentication for ad hoc calls to your own development instance: keep the password out of shell history and process lists.

```bash
install -m 600 /dev/null ~/.netrc.splunk-dev
printf 'machine localhost login admin password %s\n' "$SPLUNK_ADMIN_PASSWORD" > ~/.netrc.splunk-dev
A="curl -sk --netrc-file $HOME/.netrc.splunk-dev"

$A "https://localhost:8089/services/apps/local/acme_widget?output_mode=json"                 # installed? enabled? version?
$A "https://localhost:8089/services/data/modular-inputs?output_mode=json&count=0"            # registered input types
$A "https://localhost:8089/services/data/inputs/acme_widget_events?output_mode=json"         # configured instances, disabled flag
$A "https://localhost:8089/services/data/commands/acmewidgetscore?output_mode=json"          # command and its sharing
$A "https://localhost:8089/servicesNS/nobody/acme_widget/data/ui/views?output_mode=json&count=0"
$A "https://localhost:8089/servicesNS/nobody/acme_widget/storage/passwords?output_mode=json" # names only matter here; do not paste the output anywhere
```

Add `/acl` to an object's URL to see its owner, sharing and permissions. `splunk cmd splunkd print-modinput-config --debug <scheme> <scheme>://<name>` prints exactly what splunkd would hand a modular input. [src: upstream-app-builder]

## 6. Symptom tables

### App and configuration

| Symptom | Likely cause | Check |
|---|---|---|
| Nothing from the app works, logs are silent | Not installed, disabled, or folder name differs from `[package] id` | `ls $SPLUNK_HOME/etc/apps`, the apps REST call above |
| Conf change has no effect | Not reloaded; overridden in `local/`; typo in stanza or key | Section 3, `btool ... --debug`, `btool check` |
| Object visible in the app, not elsewhere | Not exported, or `export = SYSTEM`/`System` (ignored) | `default.meta`, the object's `/acl` |
| Object invisible to normal users | `access` lists only `admin`; on Cloud `sc_admin` is missing | `default.meta` |
| Restart requested after every change | Custom conf without `[triggers] reload.<name> = simple` | `app.conf` |
| Settings differ between cluster members | Custom conf without `conf_replication_include.<name> = true`, or a file written directly | `default/server.conf`; write through REST |
| Setup page keeps returning | `is_configured` was not written | [setup-pages.md](setup-pages.md) |

### Code

| Symptom | Likely cause | Check |
|---|---|---|
| `error while loading shared libraries: libssl...` when running by hand | Bundled interpreter started without Splunk's environment | `splunk cmd python3 ...` or `LD_LIBRARY_PATH=$SPLUNK_HOME/lib` |
| `ModuleNotFoundError` | Dependency not vendored into `bin/lib`, or `sys.path` set after the import | [python-runtime.md](python-runtime.md) section 4 |
| Works on your instance, not on another | Different Python (`python.required` missing), platform-specific wheel, absolute path | `ls $SPLUNK_HOME/bin/python3*` on the target |
| Input, command or endpoint specific | | [inputs.md](inputs.md) section 12, [search-commands.md](search-commands.md) section 8, [rest-endpoints.md](rest-endpoints.md) section 8 |

### Dashboards and visualizations

| Symptom | Likely cause | Check |
|---|---|---|
| Blank panel, no message | JavaScript exception | Browser console before anything else |
| Custom JS seems not to run | File name mismatch (case-sensitive), or code runs before the dashboard is ready | `script=` attribute; the `splunkjs/mvc/simplexml/ready!` gate |
| Old JS or CSS after an edit | Asset cache | `_bump`, hard reload, or the dev cache settings |
| `Error parsing dashboard XML: Invalid identifier` | `id` with a hyphen | Letters, digits, underscore |
| Panel empty but the search works in Search | Token unset, time range, or a post-process search using fields the base search dropped | Run the exact query with the token values |
| Custom visualization not offered | Stanza in `visualizations.conf` differs from the folder name, not exported | [dashboards-and-ui.md](dashboards-and-ui.md) |

### Packaging and AppInspect

| Symptom | Likely cause | Check |
|---|---|---|
| AppInspect reports one or two packaging failures and skips everything else | A hidden file, `local/`, wrong root folder or permissions | Build with `scripts/package_app.py`, run again |
| `check_for_valid_package_id` or version failures | Folder, `[package] id`, `[id] name` or the two versions disagree | `default/app.conf` |
| Failure in a vendored library file | Third-party code (binary, forbidden pattern) | Exclude the file if unused, or replace the dependency |
| Passes locally, fails on upload | The API runs more checks than the CLI; a different tag applies | Run the API with the tag of the destination |

## 7. Searching the internal logs

```spl
index=_internal source=*splunkd.log (log_level=ERROR OR log_level=WARN) acme_widget
index=_internal source=*splunkd.log component=ExecProcessor acme_widget
index=_internal source=*splunkd.log (component=ModularInputs OR component=PersistentScript) acme_widget
index=_internal source=*python.log acme_widget
index=_internal source=*web_service.log acme_widget
index=_internal source=*acme_widget*.log
index=_internal sourcetype=scheduler app=acme_widget | stats count by savedsearch_name status
index=_internal source=*splunkd_ui_access.log uri_path=*acme_widget* status>=400 | stats count by uri_path status
```

Limit the time range to the period since the last restart or install; older errors are noise. On Splunk Cloud these searches are the only log access, and they need a role that can search `_internal`.

## 8. When to stop and ask

After two or three honest attempts that do not converge, stop guessing. Say what was tried, quote the error exactly, name the log it came from, state the Splunk version (`splunk version`) and operating system, and say what was expected. That is also the minimum a useful question on Splunk Answers (community.splunk.com) or the community Slack needs. An unexplained behaviour may be a platform bug or an undocumented change: say so rather than paper over it.

## 9. Sources

| Tag | Source |
|---|---|
| upstream-app-builder | Splunk agent skills, `skills/splunk-app-builder/references/debugging.md` and `dev-loop.md` (Apache-2.0, commit 0b73ff9): log destinations and reload behaviour its authors confirmed on live instances |
| mi-logging | https://help.splunk.com/en/splunk-enterprise/developing-views-and-apps-for-splunk-web/10.4/modular-inputs/set-up-logging |
| btool | https://help.splunk.com/en/splunk-enterprise/administer/troubleshoot/10.0/first-steps/use-btool-to-troubleshoot-configurations |
| file-prec | https://dev.splunk.com/enterprise/docs/developapps/manageknowledge/fileprecedence |
| assetcaching | https://dev.splunk.com/enterprise/docs/developapps/manageknowledge/assetcaching |
| app-conf-spec | https://help.splunk.com/en/splunk-enterprise/administer/admin-manual/10.4/configuration-file-reference/10.4.1-configuration-file-reference/app.conf |
| cloudready | https://dev.splunk.com/enterprise/docs/planapps/cloudready |

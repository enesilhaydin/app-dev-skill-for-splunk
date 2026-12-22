# Knowledge objects an app ships

Use this file when writing or reviewing savedsearches, macros, event types, tags, search-time extractions, lookups, data models, workflow actions, roles, `indexes.conf`, `default.meta`, or any SPL the app contains. Specs are Splunk Enterprise 10.4.1; Cloud rules come from the Cloud-ready guide and the AppInspect catalog (full lists in `cloud-requirements.md`).

## Contents
1. Ground rules and the default.meta baseline
2. savedsearches.conf
3. macros.conf
4. eventtypes.conf and tags.conf
5. Search-time props/transforms and operation order
6. Lookups
7. Data models
8. workflow_actions.conf and fields.conf
9. authorize.conf
10. indexes.conf in apps
11. SPL rules for shipped searches
12. default.meta entries per object type
13. Silent failures and gotchas
14. Verify
15. Sources

## 1. Ground rules and the default.meta baseline

- **MUST** Ship every `.conf` under `default/`; never ship `local/` or `metadata/local.meta` (`check_for_local_meta`). Splunk Web writes to `local/`; move objects to `default/` and copy `local.meta` into `default.meta` before release [src: manageknowledge, anatomy].
- **MUST** Namespace everything with the app id (`acme_widget_...`): stanza names, macros, lookups, roles, field aliases. Exports are flat across apps, same-name objects collide, and Cloud merges all apps onto every search head [src: unique-names, cloud-private-apps].
- **MUST** Standard `.conf` files must parse cleanly: no duplicate stanzas, no duplicate keys, no `[default]` stanza (only custom conf files and `savedsearches.conf` may have one) [src: cloudready].
- **SHOULD** Baseline `metadata/default.meta` (Cloud-ready: write access must include `sc_admin`; export `none` unless intentionally global) [src: cloudready]:

```
[]
access = read : [ * ], write : [ admin, sc_admin ]
export = none
```

`export` accepts `none` or `system` and is case-sensitive. Add per-type export stanzas only for objects other apps must see (section 12).

## 2. savedsearches.conf

Complete scheduled report, shipped disabled:

```
[acme_widget_errors_hourly]
search = `acme_widget_index` sourcetype=acme:widget:log level=ERROR | stats count by host
dispatch.earliest_time = -61m@m
dispatch.latest_time = -1m@m
cron_schedule = 7 * * * *
enableSched = 1
disabled = 1
schedule_window = auto
allow_skew = 5m
description = Hourly count of Acme Widget errors per host
request.ui_dispatch_app = acme_widget
request.ui_dispatch_view = search
```

Complete threshold alert:

```
[acme_widget_error_spike]
search = `acme_widget_index` level=ERROR | stats count
dispatch.earliest_time = -15m@m
dispatch.latest_time = now
cron_schedule = 3,18,33,48 * * * *
enableSched = 1
disabled = 1
counttype = number of events
relation = greater than
quantity = 0
alert.suppress = 1
alert.suppress.period = 30m
alert.severity = 4
alert.track = 1
action.email = 0
```

| Key | Allowed values / default | Note |
|---|---|---|
| `search` | string | Multi-line strings do not work with `\| savedsearch` [src: savedsearches-spec] |
| `enableSched` | `0` or `1`; default 0 | Only 0 and 1 are valid [src: savedsearches-spec] |
| `cron_schedule` | cron; no default | No month or day names. Stagger minutes: when every saved search uses `*/20`, they all start together at hh:00, hh:20 and hh:40, which the spec warns against [src: savedsearches-spec] |
| `dispatch.earliest_time` / `dispatch.latest_time` | time string; default empty | Required for scheduled searches in Cloud (below) |
| `schedule_window` | minutes, or `auto`; default 0 (users with capability) | Must be shorter than the period; not recommended for every-minute searches; mutually exclusive with non-default `schedule_priority` [src: savedsearches-spec] |
| `allow_skew` | `<n>%` or duration | Skews second/minute/hour only for cron shapes `* * * * *`, `*/M * * * *`, `0 * * * *`, `0 */H * * *`, `0 0 * * *`; otherwise only the second [src: savedsearches-spec] |
| `disabled` | boolean; default false | A disabled search cannot be run [src: savedsearches-spec] |
| `counttype` / `relation` / `quantity` | `number of events\|number of hosts\|number of sources\|custom\|always` / `greater than\|less than\|equal to\|not equal to\|drops by\|rises by` / integer | With `counttype = always`, do not set relation or quantity [src: savedsearches-spec] |
| `alert.suppress`, `alert.suppress.period`, `alert.suppress.fields` | boolean; period honoured only if suppress is on; fields required when digest mode is off | [src: savedsearches-spec] |
| `alert.severity` | 1 debug .. 6 fatal; default 3 | [src: savedsearches-spec] |
| `alert.digest_mode` | default true: actions run once on the whole result set | `false` runs per result [src: savedsearches-spec] |
| `action.<name>` / `action.<name>.<param>` | boolean / value | Overrides `alert_actions.conf` for this search; alert action authoring in `alert-actions.md` |
| `request.ui_dispatch_app`, `request.ui_dispatch_view` | strings | Where the UI opens the search [src: savedsearches-spec] |

- **MUST** (Cloud) Scheduled searches define `dispatch.earliest_time` and `dispatch.latest_time` (`check_for_sched_saved_searches_earliest_time` also accepts `dispatch.index_earliest`, `earliest`/`_index_earliest` in the SPL, or `auto_summarize.dispatch.earliest_time`; `..._latest_time` accepts `dispatch.latest_time` or `dispatch.index_latest`). Without them the platform cannot bound the search [src: appinspect, cloudready].
- **MUST** (Cloud) No real-time searches: no `rt` modifiers in `dispatch.*_time` (`check_for_real_time_saved_searches_for_cloud`) [src: appinspect, cloudready].
- **MUST** (Cloud) At most 12 runs per hour and a 5-minute minimum interval; `check_for_gratuitous_cron_scheduling` wants fewer than five asterisks in the cron [src: cloudready, appinspect].
- **MUST** (Cloud) No `index=*` in `search`; no `tscollect` (`check_for_tscollect_command_usage`); no `runshellscript` (`check_runshellscript_command`); no `action.script.filename` (`check_for_sched_saved_searches_action_script_filename`); no `action.populate_lookup` (`check_for_saved_searches_populate_lookup`) [src: cloudready, appinspect].
- **MUST** Do not base an event type on a saved search (`check_for_savedsearches_used_in_eventtypes_conf`) [src: appinspect].
- **MUST** Window and cron agree: time range should equal the schedule period, with at least one minute of delay for indexing latency. Docs example: `Earliest -90m`, `Latest -30m`, `cron 30 * * * *` evaluates one hour with 30 minutes delay. Overlap double-counts events; a shorter range loses events [src: alert-tips].
- **SHOULD** Ship `disabled = 1` for anything that writes state (lookup-populating, summary-index, alert-action searches), anything that costs search slots, and anything that needs setup (index macro, credentials). Reason: a Victoria self-service install lands the app on every search head, so enabled schedules run on each one; Splunk's own checklist for admins lists the kinds of app content that arrive disabled and tells them to enable it on one head. Document the enable step in the app README. This is guidance inferred from those pages, not a literal rule [src: cloud-private-apps].
- **SHOULD** Alerts do not ship recipients: do not set `action.email.to` in `default/` (a community report says AppInspect flags it; unverified).
- **INFO** A scheduled report runs its action every run; an alert acts only when trigger conditions hold [src: alert-tips].
- **INFO** Orphaned scheduled searches (owner removed) do not run; app-shipped searches are owned by `nobody` [src: ko-governance-upstream, unverified for `nobody`].

Consistency of alert and schedule settings, from Splunk's alerting and reporting skills [src: upstream-alerting] [src: upstream-reports]:
- **SHOULD** Each field in `alert.suppress.fields` is a field the search returns; `alert.suppress.period` has an effect only with `alert.suppress = 1`; with `counttype = always` the `relation` and `quantity` settings mean nothing. `scripts/lint_app.py` reports the first two as EXT069.
- **SHOULD** The search's time range matches its schedule: a search that runs every five minutes over the last hour counts each event twelve times, one that runs hourly over the last five minutes misses most of them. State in the README how a skipped or delayed run is handled.
- **INFO** A scheduled search runs with its owner's rights and needs the `schedule_search` capability on the owner's role. An app that defines roles and ships schedules says which role is meant to own them.
- **INFO** A shipped email action states what it sends (`sendresults`, `sendcsv`, `sendpdf`) and what happens when there are no results. On Splunk Cloud recipient domains can be restricted.

## 3. macros.conf

```
[acme_widget_index]
definition = index=acme_widget
iseval = 0

[acme_widget_sourcetype(1)]
args = st
definition = sourcetype="acme:widget:$st$"
validation = match(st, "^[a-z_]+$")
errormsg = st must be lowercase letters and underscores
```

| Key | Rule |
|---|---|
| stanza | `[name]` or `[name(<numargs>)]`; macros overload by argument count [src: macros-spec] |
| `args` | comma list; letters, digits, `_`, `-`; no repeats [src: macros-spec] |
| `definition` | `$arg$` replaced everywhere, "even inside quotation marks" [src: macros-spec] |
| `validation`, `errormsg` | eval Boolean or string; NULL string means success [src: macros-spec] |
| `iseval` | default false; true means definition is an eval returning the expansion [src: macros-spec] |

- **MUST** (Cloud) An index macro must not be `index=*`: it has to name specific indexes, and its value is set when the app is set up. [src: cloudready]
- **MUST** Macros are not expanded inside quoted strings (`"foo`bar`baz"`) [src: macros-spec].
- **SHOULD** Define one index macro per app and use it in every shipped search and dashboard; admins override it in `local/macros.conf` at setup. (Pattern derived from the two rules above.)
- **SHOULD** Escape macro arguments that come from user input; `$arg$` is textual substitution (see `security.md`).

## 4. eventtypes.conf and tags.conf

```
# default/eventtypes.conf
[acme_widget_error]
search = `acme_widget_index` sourcetype=acme:widget:log (level=ERROR OR level=FATAL)
priority = 5
description = Acme Widget errors

# default/tags.conf
[eventtype=acme_widget_error]
error = enabled
```

- **MUST** Event type `search` cannot contain a pipe, a subsearch, or a reference to a report [src: eventtypes-spec].
- **MUST** `tags =` inside eventtypes.conf is deprecated; use `tags.conf`. One tag per line; do not quote the tag name; URL-encode special characters in the stanza value (`[host=emailbox]`, `[eventtype=acme_widget_error]`) [src: eventtypes-spec, tags-spec].
- **INFO** `priority` 1..10 (1 highest) orders display; `color` values: `none`, `et_blue`, `et_green`, `et_magenta`, `et_orange`, `et_purple`, `et_red`, `et_sky`, `et_teal`, `et_yellow` [src: eventtypes-spec].
- **SHOULD** Index-time sourcetype definition and CIM tagging for a data source belong in the add-on; see `data-onboarding.md`.

## 5. Search-time props/transforms and operation order

Documented sequence (earlier steps cannot see later steps' fields) [src: sequence]:

| # | Operation | Setting |
|---|---|---|
| 1 | Field filters | `field_filters.conf` |
| 2 | Inline extraction | `EXTRACT-<class>` |
| 3 | Transform extraction | `REPORT-<class>` |
| 4 | Automatic key-value | `KV_MODE` (default `auto`) |
| 5 | Field aliases | `FIELDALIAS-<class>` |
| 6 | Calculated fields | `EVAL-<field>` |
| 7 | Lookups | `LOOKUP-<class>` |
| 8 | Event types | eventtypes.conf |
| 9 | Tags | tags.conf |

```
# default/props.conf  (search head)
[acme:widget:log]
EXTRACT-acme_widget_kv = status=(?<status>\d{3}) user=(?<user>\S+)
FIELDALIAS-acme_widget_user = user AS src_user
EVAL-acme_widget_is_error = if(status>=500,1,0)
LOOKUP-acme_widget_owner = acme_widget_owners host OUTPUTNEW owner AS acme_widget_owner
REPORT-acme_widget_extra = acme_widget_extract_extra
```

```
# default/transforms.conf
[acme_widget_extract_extra]
REGEX = region=(?<region>\w+)
```

- **MUST** Respect order. A calculated field cannot use a lookup output; an alias cannot target a calculated field; `EXTRACT ... in <src_field>` cannot read fields from REPORT, KV, aliases, evals or lookups [src: sequence, props-spec].
- **MUST** `EXTRACT` needs named capture groups; `(?ms)` is prepended internally [src: props-spec].
- **MUST** `<class>` names must be unique per object type; two `LOOKUP-table` lines in one stanza collide and the last wins. Use `acme_widget_` prefixed classes [src: unique-names].
- **MUST** `FIELDALIAS` cannot map two originals to one alias (just one of them wins); use `EVAL-ip = coalesce(a,b)` instead. `AS` overwrites an existing alias and removes it when the source is empty; `ASNEW` keeps an existing value [src: props-spec].
- **MUST** `EVAL-` settings run "in parallel": `EVAL-x = y*2` sees the original `y` [src: props-spec].
- **MUST** (Cloud) Do not modify default sourcetypes from `system/default/props.conf`; pretrained sourcetypes may only get `TRANSFORMS-`/`SEDCMD-` that change host, source or sourcetype (`DEST_KEY` restricted to `MetaData:Host|Source|Sourcetype`); sourcetype names must avoid `<>?&#[]/` and `::`; no `lookup()` in `INGEST_EVAL` [src: appinspect, cloudready].
- **SHOULD** Make file-based search-time configuration on the search head tier only [src: sequence].
- **INFO** Index-time settings (`TRANSFORMS-`, `INGEST_EVAL`, line breaking, timestamps) are owned by `data-onboarding.md`. They run on the first heavy forwarder or indexer.

## 6. Lookups

```
# default/transforms.conf
[acme_widget_owners]
filename = acme_widget_owners.csv
case_sensitive_match = false
max_matches = 1
```

| Setting | Rule |
|---|---|
| `filename` | Name only, in `<app>/lookups/` or `system/lookups/`; the spec rules out a path here [src: transforms-spec] |
| `max_matches` | 1..1000; default 100 (1 when `time_field` is set) [src: transforms-spec] |
| `case_sensitive_match` | default true; KV store lookups honour false only if data is all lowercase [src: transforms-spec] |
| `match_type` | `WILDCARD(<field>)`, `CIDR(<field>)`, `EXACT(<field>)`; default EXACT [src: transforms-spec] |
| `filter`, `time_field`, `min_matches`, `default_match` | as in spec |
| `collection` / `external_type = kvstore` | KV store lookup; see `kvstore.md` |
| `external_cmd` | scripted lookup; first argument is a Python script in `bin/` [src: transforms-spec] |
| `replicate` | CSV only; default true; true needs inclusion in `replicationAllowlist` in `distsearch.conf` [src: transforms-spec] |

- **MUST** `lookups/` holds only `.csv`, `.csv.default`, `.csv.gz`, `.csv.tgz`, `.kmz` (valid CSV) (`check_lookups_allow_list`). Automatic lookup files must be in the package (`check_automatic_lookup_files_exist`). Do not ship both `x` and `x.default` (`check_for_lookups_file_name`; Cloud renames files to `.default` during install) [src: appinspect, cloudready].
- **MUST** (Cloud) If you set it, `distsearch.conf [replicationSettings] concerningReplicatedFileSize` must be under 50 MB [src: cloudready]. Keep CSVs small; large or frequently changing tables belong in the KV store (`kvstore.md`). Numeric bundle limits were not extracted (unverified).
- **MUST** Do not rely on shipping an updated lookup to change data on Cloud: an app upgrade there does not update a lookup file that already exists. Victoria preserves existing files and adds only new ones; Classic single instance overwrites; Classic single search head ignores updates; Classic SHC preserves. Ship seed data under a new file name, or populate with `outputlookup` from a search the admin enables [src: cloud-private-apps].
- **MUST** (SHC) CSV edits through Splunk Web replicate between members; files placed by the deployer follow `deployer_lookups_push_mode` (see `deployment-topology.md`) [src: sh-replication, app-conf-spec].
- **SHOULD** Lookups used only by your app stay private (no export). Export only if other apps need them, with a prefixed name.
- **UNVERIFIED** On-prem (non-clustered) behavior of lookup files on app upgrade.

## 7. Data models

- Models are JSON files: `default/data/models/<name>.json` (only `.json` allowed there) [src: cloudready]. Acceleration config goes in `datamodels.conf`:

```
[acme_widget_events]
acceleration = 0
```

- **MUST** Ship `acceleration` disabled (`acceleration = false`/`0`). `check_for_datamodel_acceleration`: when the app needs acceleration, its documentation has to tell the administrator how to switch it on in Splunk Web. On Victoria the admin enables it on the one search head that needs it [src: appinspect, cloudready, cloud-private-apps].
- **MUST** Do not call the deprecated `datamodel/acceleration` endpoint (`check_for_datamodel_acceleration_endpoint_usage`) [src: appinspect].
- **MUST** Share the model before it can be accelerated: a private data model cannot be accelerated. Set app or global read access in `default.meta` [src: dm-accel].
- **INFO** Defaults when an admin enables it: `acceleration.cron_schedule = */5 * * * *`, `acceleration.max_time = 3600`, `acceleration.max_concurrent = 3`, `acceleration.earliest_time` empty means keep for all time; the summaries use extra disk space [src: datamodels-spec].
- **SHOULD** Searches that use `tstats ... summariesonly=true` see only what the acceleration summary already holds: nothing until acceleration is on, and silently incomplete results while the summary is still building or covers less than the search range. The default `summariesonly=false` falls back to raw data for the part the summary lacks, slowly. Document which one a shipped panel uses, and do not ship `summariesonly=true` against a model the app leaves unaccelerated [src: tstats] [src: upstream-dm-accel].
- **MUST** Every tag, event type and sourcetype named in a shipped data model's constraints exists in the app or in a dependency the README names. Otherwise the model, and any summary built on it, stays empty: accelerating a model does not fix what the model selects. [src: upstream-dm-accel]
- **SHOULD** Do not assume that `tstats`, data model acceleration or report acceleration makes a shipped search faster: high-cardinality `BY` fields and summary storage can cancel the gain. Compare on the same time range and the same results before shipping either form [src: upstream-dm-accel].
- **INFO** CIM mapping and which models to feed live in `data-onboarding.md`.

## 8. workflow_actions.conf and fields.conf

```
[acme_widget_lookup_host]
type = link
label = Look up $host$ in Acme Widget
fields = host
display_location = both
link.uri = https://widgets.example.com/host/$host$
link.target = blank
link.method = get
```

- **MUST** `type` and `label` are required; without them the action is skipped. `type` is `link` or `search` (`search.search_string`, `search.app`, `search.view`, `search.target`, `search.earliest`, `search.latest`, `search.preserve_timerange`) [src: wfa-spec].
- **MUST** (Cloud) `link.uri` external links use HTTPS; allowed starts: `/`, `http://localhost`, `http://127.0.0.1`, `localhost`, `127.0.0.1`, `https://` (`check_workflow_actions_link_uri_does_not_use_http_protocol`). The spec examples use `http://`; do not copy them [src: cloudready, appinspect].
- **INFO** `display_location` is `field_menu`, `event_menu` or `both` (default both); `link.target` is `blank` (default) or `self`; `link.method` is `get` or `post` (`link.postargs.<n>.key/value` only with post); field values are URI-encoded when inserted [src: wfa-spec].
- **fields.conf**: names may contain only `a-z A-Z 0-9 . : _` and cannot start with a digit or `_`. Declare index-time fields with `[<field>] INDEXED = true` (`INDEXED_VALUE` optional). An indexed field must not share its name with a field extracted at search time. [src: fields-spec]

## 9. authorize.conf

```
[role_acme_widget_user]
importRoles = user
srchIndexesAllowed = acme_widget
srchIndexesDefault = acme_widget
srchJobsQuota = 4

[role_acme_widget_admin]
importRoles = acme_widget_user
```

- **MUST** Role names are lowercase, no spaces, colons, semicolons or slashes; values only `enabled` for capabilities; `importRoles` is a semicolon list [src: authorize-spec].
- **MUST** (Cloud) Do not alter built-in roles (`admin, sc_admin, power, user, ess_*, itoa_*, app-installer, index-manager, internal_ops_admin, internal_monitoring`), do not grant `admin_all_objects` or `change_authentication`, do not import `admin`, `sc_admin`, `splunk-system-role`, `app-installer`, `index-manager`, `internal_ops_admin` or `internal_monitoring`, do not modify roles of other apps, no `[tokens_auth]`, no `[commands:user_configurable]`, no `importRoles`/`grantableRoles` on built-in roles. Checks: `check_authorize_conf_capability_not_modified`, `check_authorize_conf_admin_all_objects_privileges`, `check_authorize_conf_has_no_user_configurable_stanza`, `check_authorize_conf_for_tokens_auth`, `check_authorize_conf_role_names` [src: cloudready, appinspect].
- **MUST** Namespace role names (`acme_widget_*`) [src: cloudready].
- **SHOULD** Prefer roles over new capabilities. Sources conflict: the spec forbids editing, removing and adding capability stanzas, Cloud-ready says to namespace capabilities you create. Treat custom capabilities as unverified [src: authorize-spec, cloudready].
- **INFO** `srchIndexesDisallowed` beats `srchIndexesAllowed`/`srchIndexesDefault`; a Settings-panel edit of a role's indexes replaces file wildcards. `*` never matches internal indexes; `_*` matches them [src: authorize-spec].
- **SHOULD** Roles grant search access to the app's index; they do not make the index exist (section 10).

## 10. indexes.conf in apps

- **MUST** (Cloud) Allowed properties only: `homePath`, `coldPath`, `thawedPath`, `frozenTimePeriodInSecs`, `disabled`, `datatype`, `repFactor`. Paths must start with `$SPLUNK_DB`; names lowercase; no `[volume:...]`; do not touch default index stanzas (`main`, `_internal`, `summary`, ...) (`check_indexes_conf_properties`, `check_indexes_conf_only_uses_splunk_db_variable`, `check_lower_cased_index_names`) [src: cloudready, appinspect].
- **UNVERIFIED** Whether Cloud vetting rejects any `indexes.conf` at all: the AppInspect description mentions `check_indexes_conf_does_not_exist` but the check is not listed on the page. Safest: do not ship `indexes.conf` for Cloud; document the index and let an `sc_admin` create it.

```
[acme_widget]
homePath   = $SPLUNK_DB/acme_widget/db
coldPath   = $SPLUNK_DB/acme_widget/colddb
thawedPath = $SPLUNK_DB/acme_widget/thaweddb
frozenTimePeriodInSecs = 7776000
```

- **INFO** Enterprise indexer clusters receive `indexes.conf` through the manager bundle, see `deployment-topology.md`.
- **SHOULD** Do not set `maxTotalDataSizeMB` and similar sizing in a shipped file; sizing is an admin decision (and not allowed in Cloud).

## 11. SPL rules for shipped searches

- **MUST** (Cloud) No `index=*`; no `tscollect`; no `runshellscript` [src: cloudready, appinspect].
- **SHOULD** Always scope by index macro and sourcetype. The search manual asks for an index, source or source type in every search where one can be given. [src: quick-tips]
- **SHOULD** Narrow time: a search that needs the last hour should not run over the default of the last 24 hours. [src: quick-tips]
- **SHOULD** Filter on indexed/default fields first, avoid leading wildcards (`*error`), list values instead of `status=5*` where practical [src: quick-tips, write-better].
- **SHOULD** Put streaming commands (`eval`, `where`, `lookup`) before non-streaming ones (`stats`, `sort`, `dedup`, `top`, `append`); non-streaming commands move processing to the search head [src: write-better].
- **SHOULD** Use `tstats` for counts over indexed fields or accelerated models; it only sees indexed data [src: tstats].
- **SHOULD** Prefer `stats` (or `lookup`) over `join` when join semantics are not needed. The `join` page recommends alternative commands "for flexibility and performance" [src: join]. An official statement ranking `transaction` against `stats` was not found (unverified); the `transaction` page documents memory controls and evicted transactions (`closed_txn`), which signals resource risk [src: transaction].
- **SHOULD** High-cardinality `BY` clauses cost memory; reduce distinct values first [src: write-better].
- **SHOULD** For repeated heavy reports, summary indexing or report acceleration [src: write-better]. Report acceleration (`auto_summarize = 1`) builds a background summary that costs storage and search time on every instance: ship it switched off, set `auto_summarize.dispatch.earliest_time` when it is offered, and say in the README what enabling it costs [src: upstream-dm-accel].
- **SHOULD** Scheduled searches should stagger minutes and use `schedule_window`/`allow_skew` (section 2).

## 12. default.meta entries per object type

Stanza name is `[<object_type>]` for all objects of the type or `[<object_type>/<url-encoded name>]` for one object [src: setperms].

| Object | `default.meta` stanza(s) | Default export advice |
|---|---|---|
| App itself | `[]` | `export = none` baseline |
| Dashboards (Simple XML and Studio) | `[views]` | keep `none`; share per view only if another app embeds it |
| Reports and alerts | `[savedsearches]` (Cloud-ready also names `[alerts]`) | keep `none` |
| Macros | `[macros]` | `system` only for a macro other apps must call |
| Event types | `[eventtypes]` | `system` if ES/other apps consume tags |
| Tags | `[tags]` | same as event types |
| props/transforms (extractions, aliases, evals, lookups defs) | `[props]`, `[transforms]` | `system` when sourcetype knowledge must apply in other apps (typical for a TA) |
| Lookup files | `[lookups]` | `none` unless shared |
| Data models | `[models]` **and** `[datamodels]` (both needed) | `system` when exported for CIM consumers |
| Workflow actions | `[workflow-actions]` | `none` or `system` as needed |
| Custom commands, alert actions, KV collections | `[commands]`, `[alert_actions]`, `[collections]` | `system` only if intended |
| Visualizations | `[visualizations]` | `system` if dashboards in other apps use them |

Object types named on the permissions page: `alert_actions`, `app`, `commands`, `models`, `datamodels`, `eventtypes`, `html`, `lookups`, `savedsearches`, `searchscripts`, `views`, `tags`, `visualizations` [src: setperms]. The names `macros`, `props`, `transforms`, `workflow-actions` are not in that table (unverified; confirm in a running instance via `/servicesNS/-/<app>/configs/conf-<file>` ACL output).

```
[]
access = read : [ * ], write : [ admin, sc_admin ]
export = none

[models/acme_widget_events]
access = read : [ * ], write : [ admin, sc_admin ]
export = system

[datamodels/acme_widget_events]
access = read : [ * ], write : [ admin, sc_admin ]
export = system

[eventtypes]
access = read : [ * ], write : [ admin, sc_admin ]
export = system
```

- **MUST** To use an object a user needs read on the app, on the category and on the object. A stricter layer wins [src: default-meta-spec].
- **MUST** Only `default.meta` ships; `metadata/` may contain only that file [src: cloudready].

## 13. Silent failures and gotchas

| Symptom | Cause | Fix |
|---|---|---|
| Field never appears | Extraction depends on a later step (for example an `EVAL` using lookup output) | Reorder per section 5 [src: sequence] |
| One of two lookups never applies | Same `LOOKUP-<class>` twice in a stanza | Unique classes [src: unique-names] |
| Alias missing | Two sources aliased to one name | Use `coalesce` in an `EVAL-` [src: props-spec] |
| Event type returns nothing | Pipe, subsearch or report in `search` | Rewrite as plain search terms [src: eventtypes-spec] |
| Macro does nothing | Used inside quotes | Move outside quotes [src: macros-spec] |
| Dashboard panel empty after install | `[models]` without `[datamodels]` stanza, or private model | Add both stanzas, share [src: setperms, dm-accel] |
| Updated lookup not applied on Cloud upgrade | Platform keeps existing file | New file name or `outputlookup` [src: cloud-private-apps] |
| Alert fires twice per window | Range longer than schedule | Align range and cron [src: alert-tips] |
| Alert never sees late data | No delay | `latest = -1m` or more [src: alert-tips] |
| Lookup edit lost after SHC push | Deployer overwrote `lookups/` | Check `deployer_lookups_push_mode` [src: app-conf-spec] |
| Same-name lookup from another app wins | Both exported `system` | Prefix names, export less [src: cloud-private-apps] |
| A table, an export or a lookup stops at 10,000 rows while the counter above it shows more | `sort` without a count keeps 10,000 results | `sort 0 <fields>` where every row must survive, above all before `outputlookup` or `collect`. `lint_app.py` reports it as EXT082 (warning before a writing command, one lead per file otherwise). From the SPL reference of the `sort` command; not re-read for this skill, seen in an audited app |

## 14. Verify

```bash
# conf syntax and btool view (Enterprise)
$SPLUNK_HOME/bin/splunk btool savedsearches list --app=acme_widget --debug | head
$SPLUNK_HOME/bin/splunk btool check
# forbidden patterns in Cloud-bound content
grep -rnE 'index\s*=\s*\*|tscollect|runshellscript|action\.populate_lookup|action\.script' default/
grep -n 'acceleration' default/datamodels.conf          # must be 0/false
test ! -f metadata/local.meta && test ! -d local
# AppInspect
splunk-appinspect inspect acme_widget.tgz --included-tags cloud
```
In Splunk: `| rest /servicesNS/-/acme_widget/saved/searches | table title disabled is_scheduled cron_schedule dispatch.earliest_time dispatch.latest_time` confirms schedules and bounds; `| rest /servicesNS/-/acme_widget/admin/macros | table title definition` confirms macros; `| inputlookup acme_widget_owners | head 3` confirms lookup definitions. The `| rest` field names are typical but were not fetched (verify).

## Sources
- manageknowledge: https://dev.splunk.com/enterprise/docs/developapps/manageknowledge
- setperms: https://dev.splunk.com/enterprise/docs/developapps/manageknowledge/setpermissionsforobjects
- anatomy: https://dev.splunk.com/enterprise/docs/developapps/createapps/appanatomy
- cloudready: https://dev.splunk.com/enterprise/docs/planapps/cloudready
- appinspect: https://dev.splunk.com/enterprise/reference/appinspect/appinspectcheck
- savedsearches-spec: https://help.splunk.com/en/splunk-enterprise/administer/admin-manual/10.4/configuration-file-reference/10.4.1-configuration-file-reference/savedsearches.conf
- macros-spec, eventtypes-spec, tags-spec, props-spec, transforms-spec, datamodels-spec, fields-spec, authorize-spec, app-conf-spec, default-meta-spec, wfa-spec: same base path with `macros.conf`, `eventtypes.conf`, `tags.conf`, `props.conf`, `transforms.conf`, `datamodels.conf`, `fields.conf`, `authorize.conf`, `app.conf`, `default.meta.conf`, `workflow_actions.conf`
- sequence: https://help.splunk.com/en/splunk-enterprise/manage-knowledge-objects/knowledge-management-manual/10.4/get-started-with-knowledge-objects/the-sequence-of-search-time-operations
- unique-names: https://help.splunk.com/en/splunk-enterprise/manage-knowledge-objects/knowledge-management-manual/10.4/get-started-with-knowledge-objects/give-knowledge-objects-of-the-same-type-unique-names
- dm-accel: https://help.splunk.com/en/splunk-enterprise/manage-knowledge-objects/knowledge-management-manual/10.4/use-data-summaries-to-accelerate-searches/accelerate-data-models
- alert-tips: https://help.splunk.com/en/splunk-enterprise/alert-and-respond/alerting-manual/10.4/create-alerts/alert-scheduling-tips
- quick-tips, write-better: https://help.splunk.com/en/splunk-enterprise/search/search-manual/10.4/optimize-searches/ (`quick-tips-for-optimization`, `write-better-searches`)
- tstats, join, transaction: https://help.splunk.com/en/splunk-enterprise/spl-search-reference/10.4/search-commands/ (`tstats`, `join`, `transaction`)
- sh-replication: https://help.splunk.com/en/splunk-enterprise/administer/distributed-search/10.4/update-search-head-cluster-members/configuration-updates-that-the-cluster-replicates
- cloud-private-apps: https://help.splunk.com/en/splunk-cloud-platform/administer/admin-manual/10.9/manage-apps-and-add-ons-in-splunk-cloud-platform/manage-private-apps-on-your-splunk-cloud-platform-deployment
- ko-governance-upstream: Splunk agent skills `knowledge-object-governance` (Apache-2.0), not official docs
- upstream-dm-accel, upstream-alerting, upstream-reports: Splunk agent skills `data-model-and-search-acceleration`, `alerting-and-notable-workflows`, `report-authoring-specialist` (Apache-2.0, commit 0b73ff9); statements of those skills, not official documentation

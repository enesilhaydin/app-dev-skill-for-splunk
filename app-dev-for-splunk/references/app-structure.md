# App structure: directories, app.conf, app.manifest, default.meta, custom confs

Load this when creating or reviewing the skeleton of an app or add-on. Covers where files go, the app.conf and default.meta contents that vetting checks, custom conf files and naming. Applies to Splunk Enterprise 10.4 and Splunk Cloud Platform unless a bullet says otherwise.

## Contents
1. Directory anatomy
2. default/ vs local/ and precedence
3. app.conf reference and recommended file
4. app.manifest
5. metadata/default.meta
6. Custom conf files (spec, reload, SHC replication)
7. README and static assets
8. Naming and namespacing
9. Silent failures and gotchas
10. Verify
11. Sources

Siblings: [rules.md](rules.md) for the global rule list, [python-runtime.md](python-runtime.md) for `python.required`, [packaging-and-release.md](packaging-and-release.md) for building the archive, [cloud-requirements.md](cloud-requirements.md) for Cloud vetting, [knowledge-objects.md](knowledge-objects.md) for object ACLs.

## 1. Directory anatomy

```
acme_widget/
├── app.manifest                      # packaging metadata (section 4)
├── README.md                         # purpose, prerequisites, author, support contact
├── LICENSE.txt                       # referenced from app.manifest info.license.text
├── default/                          # everything you ship; never written by Splunk at runtime
│   ├── app.conf
│   ├── alert_actions.conf  collections.conf  inputs.conf  restmap.conf  web.conf
│   ├── transforms.conf  props.conf  savedsearches.conf  commands.conf
│   ├── server.conf                   # only [shclustering] conf_replication_include.* for custom confs
│   └── data/ui/
│       ├── views/*.xml               # dashboards, setup view
│       ├── nav/default.xml           # app navigation
│       └── alerts/<action>.html      # alert action UI fragment
├── local/                            # runtime/admin overrides; do NOT ship (section 2)
├── metadata/
│   └── default.meta                  # permissions and export; ship only default.meta
├── bin/                              # scripts: inputs, alert actions, REST handlers, commands
│   └── lib/                          # vendored third-party packages (see python-runtime.md)
├── lookups/                          # CSV lookup files
├── README/                           # *.conf.spec for custom confs and modular inputs
│   ├── inputs.conf.spec  alert_actions.conf.spec  acme_widget_settings.conf.spec
├── static/                           # appIcon.png, appIcon_2x.png, screenshot
└── appserver/
    ├── static/                       # JS, CSS, images served by Splunk Web; alert action icon
    └── controllers/                  # legacy CherryPy endpoints (avoid; see rest-endpoints.md)
```

- **INFO**. Dev-guide placement: alert action script in `bin/<name>.py`, UI in `default/data/ui/alerts/<name>.html`, icon in `appserver/static/`, modular input spec in `README/inputs.conf.spec`, script in `bin/`. [src: caa-config] [src: caa-ui] [src: modinput-config]
- **MUST**. `metadata/` contains only META files. Fails `check_metadata_allow_list`. [src: appinspect-ref]
- **MUST**. `lookups/` contains only CSV, CSV.DEFAULT, CSV.GZ, CSV.TGZ, KMZ or valid CSV content. Fails `check_lookups_allow_list`. Do not ship both `x` and `x.default` (`check_for_lookups_file_name`). [src: appinspect-ref]
- **MUST**. Package contains a `default/app.conf` and more than app.conf alone (`check_that_extracted_splunk_app_contains_default_app_conf_file`, `check_that_extracted_splunk_app_does_not_contains_only_app_conf_file`). [src: appinspect-ref]
- **MUST**. No `local/` runtime state that is machine specific: `local/passwords.conf` fails `check_that_local_passwords_conf_does_not_exist` (a password file cannot be carried from one instance to another); `local.meta` fails `check_for_local_meta`. [src: appinspect-ref]
- **MUST**. Execute bits: files outside `bin/` and `appserver/controllers/` must not be executable. Splunk recommends 644 for everything outside `bin/`, 644 for `bin/` scripts started through an interpreter, 755 for `bin/` scripts started directly. Fails `check_for_bin_files`. [src: appinspect-ref]
- **MUST**. No Windows-specific components for Cloud (`check_that_app_contains_any_windows_specific_components`: Cloud runs Linux x64). [src: appinspect-ref]
- **SHOULD**. Keep the app folder name short; the dev guide warns about long Windows paths. [src: create-app]

## 2. default/ vs local/ and precedence

- **INFO**. Splunk reads system, then app, then user directories and merges them; on conflict the highest priority wins. Order for a file, lowest to highest: `etc/system/default`, `etc/system/local`, `etc/apps/<app>/default`, `etc/apps/<app>/local`, `etc/users/<user>/<app>/default`, `etc/users/<user>/<app>/local`. [src: file-prec]
- **INFO**. This is the order for app-context (search-time) activity. Global-context settings (indexing, inputs) use a different layering and app-name ordering; see the Admin Manual precedence page (not fetched). [src: file-prec]
- **MUST**. Ship configuration in `default/`. Admins and the UI write overrides to `local/`; if you ship in `local/`, upgrades overwrite admin changes or the reverse. Splunk Web edits land in `local/` and `local.meta`; migrate wanted values to `default/` and `default.meta` before packaging. [src: rbac] [src: create-app]
- **MUST**. Never edit `etc/system/default`. The specs repeat that configuration files in the default directory are never to be changed or copied. [src: alert-actions-spec]
- **SHOULD**. Never rely on a value an admin might override in `local/` as a constant inside code: read it at runtime from the conf (REST `configs/conf-<name>` or the SDK).
- **INFO**. Two copies of the same conf stanza in different apps are merged by app-name ordering with no layering for collections: a collection that appears in more than one `collections.conf` file is not layered, and standard conf file precedence is used. Namespace to avoid collisions (section 8). [src: transforms-spec]
- **INFO**. Restart behaviour: the Splunk platform must be restarted before edits made to `app.conf` by hand are reloaded. For view and static changes use `http://<host>:<port>/debug/refresh` during development. [src: app-conf-spec] [src: create-app]

## 3. app.conf

### 3.1 Reference table (10.4.1 spec)

| Stanza | Key | Allowed values / default | Level | Notes |
|---|---|---|---|---|
| `[id]` | `name`, `version`, `group` | `version` = Major.Minor.Revision, optional `+`/`-` suffix, no spaces | MUST | AppInspect needs `[id]` or `[launcher]` `version` in semver (`check_version_is_valid_semver`, `check_valid_version_number`). Keep `[id]` and `[launcher]` versions equal (upstream convention). |
| `[launcher]` | `version`, `description`, `author` | description <= 200 chars; author = splunk.com username for Splunkbase | MUST | Splunkbase validates description. |
| `[launcher]` | `remote_tab` | Launcher app only | MUST NOT | The spec reserves it for the Launcher app; no other app may set it. |
| `[package]` | `id` | letters, digits, `.`, `_`; not ending in `.`; not CON PRN AUX NUL COM1-9 LPT1-9; must equal folder name | MUST for Splunkbase; SHOULD otherwise | `check_for_valid_package_id`; also must not equal a default Splunk app name (`check_for_default_splunk_app`). |
| `[package]` | `check_for_updates` | boolean, default true | MUST be `false` for private apps | `check_for_updates_disabled`. |
| `[package]` | `show_upgrade_notification` | boolean, default false | INFO | |
| `[install]` | `build` | positive integer | MUST | Both `version` and `build` must change in every release; cache-busts `appserver/static`. |
| `[install]` | `is_configured` | boolean, default false | MUST ship `false` | `check_that_setup_has_not_been_performed`. Flipped at runtime (setup-pages.md). |
| `[install]` | `state` | `enabled` / `disabled` | INFO | Default enabled. |
| `[install]` | `state_change_requires_restart` | boolean, default false | MUST NOT enable | `check_state_change_requires_restart`. |
| `[install]` | `allows_disable` | boolean, default true | INFO | |
| `[install]` | `install_source_checksum`, `install_source_local_checksum` | written by Splunk | MUST NOT set | `check_no_install_source_checksum`. |
| `[install]` | `python.required` / `python.version` | only used "When 'installit.py' exists" | INFO | Do not ship `installit.py`; see python-runtime.md. |
| `[ui]` | `label` | 5-80 chars, no "Splunk For" prefix | MUST | `check_for_valid_ui_label`. |
| `[ui]` | `is_visible` | boolean | MUST | To be available in Splunk Web an app needs at least one view. Add-ons without views: `false`. |
| `[ui]` | `show_in_nav` | boolean | INFO | Global app dropdown. |
| `[ui]` | `setup_view` | view name (no extension) | SHOULD | See setup-pages.md. |
| `[ui]` | `supported_themes` | spec contradicts itself (it lists `dark` and `light` as values, then says the value has to be `light`) | INFO | Omit unless tested. |
| `[ui]` | `is_manageable` | removed, no effect | MUST NOT | |
| `[ui]` | `docs_section_override`, `attribution_link` | string; link must start `http://` or `https://` | INFO | |
| `[triggers]` | `reload.<conf_name>` | `simple`, `access_endpoints <url>`, `http_get <url>`, `http_post <url>` pass vetting; `never` and `rest_endpoints` do not | MUST per custom conf | Name without `.conf`. `check_reload_trigger_value`, `check_reload_trigger_for_all_custom_confs`. |
| `[shclustering]` | `deployer_push_mode` | `full`, `merge_to_default`, `local_only`, `default_only`; default `merge_to_default` (non built-in apps) | INFO | Admin concern; leave unset. |
| `[shclustering]` | `deployer_lookups_push_mode` | `preserve_lookups`, `always_preserve` (default), `always_overwrite`, `overwrite_on_change` | INFO | Matters if lookups are mutable runtime state. |
| `[credentials_settings]` | `verify_script`, `python.required` | | INFO | Python verify script must declare `python.required` (`check_app_conf_credentials_settings_python_required`). |
| `[credential:<realm>:<user>]` | `password` | clear text allowed by spec | MUST NOT use | Secrets go to `storage/passwords`; plaintext secrets fail vetting. |
| `[diag]` | `extension_script`, `data_limit` (default 100MB), `default_gather_lookups` | | INFO | Only for diag extensions; script must be in `bin/`, simple filename. |
| `[data_management]` | `plugin_enabled` | default false | INFO | |

Sources for the table: [src: app-conf-spec] [src: appinspect-ref] and, for the `reload` values that pass vetting, [src: appinspect-src].

- **MUST**. Custom conf without a `[triggers]` line forces a restart on every app state change: the spec says Splunk Enterprise requires a restart after every state change when an app uses a custom config file and has no `[triggers]` settings. [src: app-conf-spec]
- **INFO**. Built-in conf files need no trigger: `etc/system/default/app.conf` already carries one. [src: app-conf-spec]
- **INFO**. Icons and screenshots have no app.conf key. [src: app-conf-spec]

### 3.2 Recommended complete app.conf

```ini
# default/app.conf  (acme_widget, Splunk Enterprise 10.x / Splunk Cloud)
[id]
group = acme
name = acme_widget
version = 1.0.0

[launcher]
author = Acme Corp
description = Collects widget telemetry and raises alerts. Requires an Acme API token.
version = 1.0.0

[package]
id = acme_widget
check_for_updates = false

[install]
is_configured = false
build = 1

[ui]
is_visible = true
label = Acme Widget
setup_view = acme_widget_setup

[triggers]
reload.acme_widget_settings = simple
```

- **SHOULD**. Drop `setup_view` if the app has no setup page; drop `[triggers]` if there is no custom conf. Raise `build` and both `version` values on every release that changes `appserver/static` or `static`. [src: app-conf-spec]
- **SHOULD**. For a Splunkbase-published app that wants update notifications, omit `check_for_updates` or set it per Splunkbase policy; `false` is required only for private apps. [src: appinspect-ref]

## 4. app.manifest

- **SHOULD**. Ship `app.manifest` at the app root. AppInspect `check_that_app_passes_slim_validation_for_appinspect` accepts an app with a valid manifest or one from which a manifest "can generate one"; the upstream setup skill ships one because `check_for_valid_package_id` reported a missing manifest. Required by `.dependencies` packages (`check_that_splunk_app_package_with_static_dependencies_has_app_manifest`). [src: appinspect-ref] [src: upstream-setup]
- **MUST** (schema 2.0.0). `schemaVersion = "2.0.0"`, `supportedDeployments` and `targetWorkloads` are listed as required members. Defaults if omitted by tooling: `["_standalone", "_distributed"]` and `["*"]`. Schema 2.0.0 is for Packaging Toolkit 1.0.0+; 1.0.0 for 0.8.0+. [src: manifest-schema]
- **INFO**. Values. `supportedDeployments`: `*`, `_standalone`, `_distributed`, `_search_head_clustering`. `targetWorkloads`: `*`, `_search_heads`, `_indexers`, `_forwarders`. `dependencies.<name>.targetOS`: `*`, `_mac`, `_windows`, `_linux_x86`, `_linux_x86_64`. `info.id.name` is the only required member of `info.id`. Splunk does not enforce `platformRequirements` so far. [src: manifest-schema]
- **SHOULD**. Set `info.id.name` equal to `[package] id`, and `info.id.version` equal to app.conf `version`.
- **INFO**. The 2.0.0 table on the page lists only members that changed from 1.0.0; the rest (`info`, `dependencies`, `tasks`, `inputGroups`, `incompatibleApps`, `platformRequirements`) carry over. [src: manifest-schema]

```json
{
  "schemaVersion": "2.0.0",
  "info": {
    "title": "Acme Widget",
    "id": { "group": "acme", "name": "acme_widget", "version": "1.0.0" },
    "author": [{ "name": "Acme Corp", "email": "support@example.com", "company": "Acme Corp" }],
    "releaseDate": null,
    "description": "Collects widget telemetry and raises alerts.",
    "classification": { "intendedAudience": "IT Professionals", "categories": ["IT Operations"], "developmentStatus": "Production/Stable" },
    "commonInformationModels": null,
    "license": { "name": "Apache License, Version 2.0", "text": "./LICENSE.txt", "uri": null },
    "privacyPolicy": { "name": null, "text": null, "uri": null },
    "releaseNotes": { "name": null, "text": "./README.md", "uri": null }
  },
  "dependencies": {},
  "supportedDeployments": ["_standalone", "_distributed", "_search_head_clustering"],
  "targetWorkloads": ["_search_heads"],
  "tasks": [],
  "inputGroups": {},
  "incompatibleApps": {},
  "platformRequirements": { "splunk": { "Enterprise": "*" } }
}
```

- **INFO**. Change `targetWorkloads` to include `_forwarders` when `inputs.conf` or `bin/` input scripts must run on forwarders; use `_indexers` for index-time props/transforms. The example manifest on the schema page uses `["_search_heads"]`. [src: manifest-schema]
- **INFO**. Known mismatch: the upstream setup skill's minimal manifest omits both required fields. Include them. [src: upstream-setup] [src: manifest-schema]

## 5. metadata/default.meta

### 5.1 Syntax
- Stanza forms: `[]` (the app), `[<category>]` (all objects of a type), `[<category>/<object>]` (one object, URL-encoded name, e.g. `[savedsearches/Acme%20Widget%20Errors]`). Keys: `access = read : [ roles ], write : [ roles ]`, `export = system|none`, `owner = <user>`. [src: default-meta-spec] [src: rbac]
- Categories in the dev guide: `alert_actions`, `app`, `commands`, `models` and `datamodels` (data models need both stanzas), `eventtypes`, `html`, `lookups`, `savedsearches`, `searchscripts`, `views`, `tags`, `visualizations`. [src: rbac]
- A custom conf file can have its own stanza named after the file, e.g. `[acme_widget_settings]` (upstream setup skill pattern). [src: upstream-setup]
- **MUST**. Layered access: to use an object a user needs read on the app, on the category and on the object; any layer denying read hides it. Users must have write access to an app before they can add objects to it or remove objects from it. [src: default-meta-spec]
- **MUST**. `export` does not widen access: even with the export in place, read access to the containing app, the category and the object is still required of users. Default scope is the owning app only; `export = system` makes the object visible in all apps. [src: default-meta-spec]
- **MUST**. `export` is case-sensitive: `system` or `none`; `System` or `SYSTEM` is not honoured, and AppInspect does not flag it (`scripts/lint_app.py` does, as META rules). [src: upstream-app-builder] [src: skill-tests]
- **MUST NOT**. Ship `local.meta` (`check_for_local_meta`). Save permissions in `default.meta`. [src: rbac] [src: appinspect-ref]
- **MUST NOT**. Global `write : [ * ]` (`check_meta_default_write_access`). [src: appinspect-ref]
- **MUST**. Name `sc_admin` next to `admin` in ACLs that restrict access, or the object is unreachable on Cloud (`check_kos_are_accessible`). [src: appinspect-ref] [src: upstream-setup]
- **INFO**. `version` and `modtime` keys appear in Splunk-written `local.meta` but are not documented in the 10.4.1 spec or the dev guide; do not author them. (unverified)

### 5.2 Recommended baseline

```ini
# metadata/default.meta
[]
access = read : [ * ], write : [ admin, sc_admin ]
export = none

[views]
access = read : [ * ], write : [ admin, sc_admin ]

[alert_actions/acme_widget_notify]
access = read : [ * ], write : [ admin, sc_admin ]
export = system

[acme_widget_settings]
access = read : [ admin, power, sc_admin ], write : [ admin, sc_admin ]
export = none

[lookups]
access = read : [ * ], write : [ admin, sc_admin ]
export = none
```

- **SHOULD**. Start closed (`export = none`) and export per type or per object only what other apps must see. Reason: an exported name sits in the global namespace and can collide with other apps (section 8).
- **SHOULD**. Alert actions must be exported to appear in the Trigger Actions list outside your app; the dev guide uses `[alert_actions]` with `export = system`. Prefer a per-action stanza as above. [src: caa-config]
- **SHOULD**. Settings conf and anything holding config for secrets: restrict read to admin roles, as above.

## 6. Custom conf files

- **MUST**. Document every custom conf in `README/<name>.conf.spec`. Format: `[stanza]` header at column 0, then `key = <type>` lines, then `*` description lines. Values after `=` are optional and ignored. Stanza and params must start at the beginning of the line. Scheme/parameter identifiers match `[0-9a-zA-Z][0-9a-zA-Z_-]*`. [src: modinput-config] [src: upstream-setup]

```
# README/acme_widget_settings.conf.spec
[<stanza>]
api_base_url = <string>
* Base URL of the Acme API. Must start with https://.
* No default.
poll_interval_seconds = <integer>
* Seconds between polls. Must be between 30 and 3600.
* Default: 300
```

- **MUST NOT**. Document secret fields in a spec; secrets never live in a conf file (use `storage/passwords`, setup-pages.md). [src: upstream-setup]
- **SHOULD**. Treat the spec as documentation only. The `configurations` REST endpoint does not enforce types; consumers must re-validate every value. [src: upstream-setup]
- **MUST**. Add `reload.<name> = simple` under `[triggers]` in app.conf for every custom conf, or each enable/disable/update of the app triggers a restart. `simple` means that reloading the custom configuration file involves no special action on the part of Splunk Enterprise, so your code must read the conf fresh. Fails `check_reload_trigger_for_all_custom_confs` and `check_reload_trigger_for_meta`. Only `simple`, `access_endpoints`, `http_get`, `http_post` pass `check_reload_trigger_value`. [src: app-conf-spec] [src: appinspect-ref] [src: appinspect-src]
- **MUST**. Replicate custom confs across a search head cluster. Add `default/server.conf`:

```ini
[shclustering]
conf_replication_include.acme_widget_settings = true
```

  The spec states that the setting decides whether changes to a given type of `*.conf` file are replicated by Splunk, together with any associated permissions in `*.meta` files, and that it defaults to `false`. Missing line fails `check_custom_conf_replication`. [src: server-conf-spec] [src: appinspect-ref]
- **INFO**. Whether an app-level `server.conf` is honoured for this key at runtime, versus system-level only, is not stated in the pages read. AppInspect asks for it in the app. (unverified at runtime)
- **INFO**. Do not ship `default/<settings>.conf` for a file written by a setup page; the `configurations` endpoint creates it in `local/` on first save. Ship it only when you need real defaults. [src: upstream-setup]

## 7. README and static assets

- **MUST**. Top-level `README` (plain text or `.md`) with: purpose and how it works, prerequisites and dependencies, developer, support contact. [src: create-app]
- **INFO**. Icons go in `static/` (not `appserver/static/`), PNG, case-sensitive names, preferably 24-bit transparency: `appIcon.png` 36x36 and `appIcon_2x.png` 72x72 (app list); `appIconAlt.png` and `appIconAlt_2x.png` (app menus; Alt sizes not fully captured, 72x72 for `_2x`). Splunkbase uses the first found in the order `appIcon_2x.png`, `appIcon.png`, `appIconAlt_2x.png`, `appIconAlt.png`. [src: create-app] [src: app-conf-spec]
- **INFO**. The app.conf spec states `appIcon.png` is 36x36 and a screenshot `static/screenshot.png` is 623x350 PNG; "the capital "I" is required!". [src: app-conf-spec]
- **INFO**. Alert action icon is separate: `appserver/static/<icon>.png`, 48x48 recommended. [src: caa-config]
- **SHOULD**. Increment `[install] build` whenever `appserver/static` or `static` changes, or browsers keep cached JS/CSS. [src: create-app]

## 8. Naming and namespacing

- **MUST**. App folder name equals `[package] id`; use lowercase letters, digits and `_`. The spec permits `.` but the Splunk Web create-app form refuses a folder name with a dot in it; avoid it. [src: app-conf-spec] [src: create-app]
- **MUST**. Do not name the app like a default Splunk app (`check_for_default_splunk_app`). Label 5-80 chars, never starting with "Splunk For"; the Splunkbase naming rules (own brand first, no full Splunk product name in the title) are in [packaging-and-release.md](packaging-and-release.md). [src: appinspect-ref] [src: app-conf-spec]
- **MUST**. Alert action stanza names are global: uniqueness of the name is required across the whole Splunk platform deployment. Use `acme_widget_<verb>`. [src: caa-config]
- **MUST**. Modular input scheme names must not be `batch fifo monitor script splunktcp tcp udp`. Use `acme_widget_<source>`. [src: modinput-config]
- **SHOULD**. Prefix everything else with the app id: custom conf files (`acme_widget_settings.conf`), KV collections (`acme_widget_state`), lookups, macros, saved searches, sourcetypes (`acme:widget:event`), indexes, REST `match` paths (`/acme_widget/...`), custom capabilities (`acme_widget_admin`), log files (`acme_widget.log`). Reason: exported objects share one global namespace and collections do not layer, so a clash silently picks one winner. [src: transforms-spec] [src: default-meta-spec]
- **SHOULD**. Never reuse a built-in sourcetype, index or conf name for a custom conf.
- **MUST NOT**. Read or write files inside another app's directory (`etc/apps/<other_app>/...`), and do not depend on a path there. Reason: it breaks when the other app is renamed, disabled, upgraded or re-permissioned, and nobody looking at either app can see the link. Keep what the app needs inside the app; to use another app's data, go through its exported knowledge objects or a REST endpoint, and declare the dependency in `app.manifest`. `lint_app.py` reports such paths in `bin/` as EXT080. [src: lantern-best-practices]

## 9. Silent failures and gotchas

| Symptom | Cause | Fix |
|---|---|---|
| Splunk restarts or asks for a restart on every app enable/disable | Custom conf without `reload.<name>` | Add `reload.<name> = simple` |
| App icon not shown | Wrong folder or lowercase "i" | `static/appIcon.png`, capital I |
| Old JS/CSS after upgrade | `build` unchanged | Increment `[install] build` |
| Object invisible on Cloud | ACL names `admin` only | Add `sc_admin` |
| Exported object not visible elsewhere | `export = System` or user lacks read on category | `export = system`; check `[]` and category ACLs |
| Settings not replicated across SHC | No `conf_replication_include` | Add to `default/server.conf` |
| Setup page shown again after save | `is_configured` write failed | See setup-pages.md |
| App fails vetting with "no id" | Missing `[id]` or `[package] id` | Section 3.2 |

## 10. Verify

```bash
splunk-appinspect inspect acme_widget --mode test
splunk-appinspect inspect acme_widget --mode precert
python3 scripts/lint_app.py acme_widget            # check the script's --help for exact arguments
find acme_widget -type f -perm /111 -not -path '*/bin/*'   # GNU find: no stray exec bits outside bin/
curl -sk -u admin "https://localhost:8089/services/apps/local/acme_widget?output_mode=json" | jq '.entry[0].content | {version,configured,visible}'
```
- `splunk btool app list install --debug` shows which file supplies `is_configured` and `build` (standard btool usage; not from a page that was read, unverified).

## 11. Sources

| Tag | URL |
|---|---|
| app-conf-spec | https://help.splunk.com/en/splunk-enterprise/administer/admin-manual/10.4/configuration-file-reference/10.4.1-configuration-file-reference/app.conf |
| default-meta-spec | https://help.splunk.com/en/splunk-enterprise/administer/admin-manual/10.4/configuration-file-reference/10.4.1-configuration-file-reference/default.meta.conf |
| server-conf-spec | https://help.splunk.com/en/splunk-enterprise/administer/admin-manual/10.4/configuration-file-reference/10.4.1-configuration-file-reference/server.conf |
| transforms-spec | https://help.splunk.com/en/splunk-enterprise/administer/admin-manual/10.4/configuration-file-reference/10.4.1-configuration-file-reference/transforms.conf |
| alert-actions-spec | https://help.splunk.com/en/splunk-enterprise/administer/admin-manual/10.4/configuration-file-reference/10.4.1-configuration-file-reference/alert_actions.conf |
| manifest-schema | https://dev.splunk.com/enterprise/reference/packagingtoolkit/pkgtoolkitappmanifest |
| rbac | https://dev.splunk.com/enterprise/docs/developapps/manageknowledge/setpermissionsforobjects/ |
| create-app | https://dev.splunk.com/enterprise/docs/developapps/createapps/ |
| file-prec | https://dev.splunk.com/enterprise/docs/developapps/manageknowledge/fileprecedence/ |
| caa-config | https://dev.splunk.com/enterprise/docs/devtools/customalertactions/configappcaa |
| caa-ui | https://dev.splunk.com/enterprise/docs/devtools/customalertactions/createuicaa |
| modinput-config | https://help.splunk.com/en/splunk-enterprise/developing-views-and-apps-for-splunk-web/10.4/modular-inputs/modular-inputs-configuration |
| appinspect-ref | https://dev.splunk.com/enterprise/reference/appinspect/appinspectcheck |
| upstream-setup | Splunk agent skills, `skills/splunk-setup-page-builder/SKILL.md` and `references/appinspect-checklist.md` (Apache-2.0, commit 0b73ff9) |
| appinspect-src | splunk-appinspect 4.4.1 (PyPI wheel), `splunk_appinspect/default_checks/check_app_configuration_file.py`: `VALID_EXTERNAL_RELOAD_TRIGGER_TYPES` |
| upstream-app-builder | Splunk agent skills, `skills/splunk-app-builder/references/exporting.md` and `ext-search-commands.md` (Apache-2.0, commit 0b73ff9) |
| skill-tests | Test runs made while writing this skill (2026-12-21, AppInspect CLI 4.4.1): a package with `export = SYSTEM` passed the check |
| lantern-best-practices | https://lantern.splunk.com/Manage_Performance_and_Health/Using_best_practices_for_developing_Splunk_apps (Splunk Lantern, section "Don't access other directories in other apps") |

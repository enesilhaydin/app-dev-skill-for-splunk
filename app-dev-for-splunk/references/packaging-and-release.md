# Packaging and release

Load this when turning an app directory into an installable package, validating it, publishing it on Splunkbase or installing it on Splunk Cloud, and when releasing a new version. Most rejected packages fail on hygiene, not on code: what the developer's machine leaks into the archive.

## Contents
1. Before packaging
2. Building the archive
3. app.manifest and the Packaging Toolkit
4. Versioning
5. Validating: which tags, how to read the report
6. Splunkbase
7. Splunk Cloud private apps
8. Enterprise distribution
9. Releasing an update
10. Release checklist
11. Sources

## 1. Before packaging

- **MUST** Everything the app ships is in `default/` and `metadata/default.meta`. Move wanted settings out of `local/` and `local.meta` (Splunk Web writes there while you develop) and do not ship either. [src: anatomy]
- **MUST** No secrets, internal host names, IP addresses or absolute paths from the development environment anywhere in the package: conf files, code, comments, samples, lookups, README. `is_configured` is false. [src: splunkbase-std] [src: ai-catalog]
- **MUST** Runtime dependencies are vendored for the target platform, with nothing compiled for the development machine and no `__pycache__` or `.lock` files ([python-runtime.md](python-runtime.md) section 4).
- **MUST** Development switches are gone: caching disabled in `web.conf`, debug log levels, test inputs, enabled schedules that should ship disabled.
- **MUST** A README at the app root covers purpose, supported versions and requirements, installation per tier, configuration, troubleshooting, what the app sends to external services, and a support contact. Splunkbase and Cloud vetting both require the documentation of dependencies and external calls. [src: splunkbase-std] [src: cloudvetting] [src: create-app]
- **MUST** `python3 scripts/lint_app.py <app>` shows no errors.

## 2. Building the archive

```bash
python3 scripts/package_app.py acme_widget -o dist            # -> dist/acme_widget-1.0.0.tgz
python3 scripts/package_app.py acme_widget -o dist --dry-run  # list what would be kept and skipped
python3 scripts/lint_app.py dist/acme_widget-1.0.0.tgz        # lint the finished package
```

`package_app.py` builds the archive member by member, so the result does not depend on the operating system or the installed `tar`: one root folder named after `[package] id`; no `local/`, `metadata/local.meta`, dotfiles, `__MACOSX`, `__pycache__`, compiled Python, editor or OS debris, lock files; directories 755, files 644, 755 only for files under `bin/` that were executable; owner names removed; symlinks that leave the app and nested archives refused; then it reopens the archive and verifies it. Set `SOURCE_DATE_EPOCH` for a byte-identical rebuild.

Alternatives, each with a trap:

| Tool | Command | Watch out for |
|---|---|---|
| tar | `COPYFILE_DISABLE=1 tar --format ustar -cvzf acme_widget.tar.gz acme_widget` | Run from the parent directory. Without `COPYFILE_DISABLE=1` macOS adds `._*` files that fail vetting. Ships whatever is in the folder, `local/` and dotfiles included. |
| Packaging Toolkit | `slim package -o dist acme_widget` | Needs `app.manifest`. Skips `.DS_STORE`, `Thumbs.db`, `*.py[co]`, `/default/indexes.conf`, `/local/*`, `/metadata/local.meta`; more through `.slimignore`. Output is named `<group>-<name>-<version>.tar.gz`. |
| Splunk CLI | `splunk package app acme_widget` | Merges `local/` into `default/` and includes `local.meta` unless `-exclude-local-meta true` is given; the result then fails AppInspect. Writes `$SPLUNK_HOME/share/splunk/app_packages/<app>.spl`. |
| UCC | `ucc-gen package --path output/acme_widget` | Package the build output, never the source tree. Ignores `.slimignore` and manifest dependencies. |

[src: package-apps] [src: slim-cli] [src: splunk-cli] [src: ucc-cmds]

- **MUST** Accepted extensions are `.tgz`, `.tar.gz` and `.spl` (a gzip tar under another name). Exactly one top-level folder, named after the app id. [src: cloudready] [src: splunkbase-std]
- **INFO** A package for Splunk Web needs at least `default/app.conf` and a navigation file. [src: package-apps]

## 3. app.manifest and the Packaging Toolkit

`app.manifest` (JSON at the app root) describes the app for the Packaging Toolkit: identity, dependencies, supported deployments, target workloads. AppInspect validates it when present and generates one when absent, so it is optional for a simple app and required when the package declares dependencies. [src: ai-catalog] [src: manifest]

```bash
pip install splunk-packaging-toolkit
slim generate-manifest acme_widget -o acme_widget/app.manifest
slim validate acme_widget
slim package -o dist acme_widget
```

- **MUST** Keep the manifest consistent with `app.conf`: `info.id.name` equals `[package] id`, `info.id.version` equals `[launcher] version`. A version changed in one place only is a common AppInspect failure. [src: ai-guide]
- **MUST** Schema 2.0.0 requires `supportedDeployments` (`_standalone`, `_distributed`, `_search_head_clustering`, or `*`) and `targetWorkloads` (`_search_heads`, `_indexers`, `_forwarders`, or `*`). Minimal example and field list: [app-structure.md](app-structure.md) section 4. [src: manifest]
- **INFO** Dependencies on other apps: `"dependencies": {"<group>-<name>": {"version": ">=1.0.0"}}`. A `package` entry bundles the dependency inside the archive as a static dependency under `.dependencies/`; Splunk Cloud accepts dynamic dependencies only. [src: slim-guide] [src: cloud-private-apps]
- **INFO** `slim partition` splits one app into packages per tier, driven by `targetWorkloads` and `@placement` annotations in spec files. [src: slim-cli]

## 4. Versioning

- **MUST** `[launcher] version` and `[id] version` are identical and of the form `Major.Minor.Revision`; pre-release suffixes such as `1.2.0-beta` are allowed, spaces are not. Checks: `check_valid_version_number`, `check_version_is_valid_semver`. [src: app-conf-spec] [src: ai-catalog]
- **MUST** Every release changes both `version` and `[install] build` (a positive integer). The build number is what makes browsers drop cached JS and CSS, and Splunk Cloud refuses an upload with unchanged version and build as already installed. [src: app-conf-spec] [src: cloud-private]
- **MUST** A Splunkbase release cannot reuse a version number that was published before. [src: splunkbase-std]
- **SHOULD** Use the major number for changes that need action from the administrator (renamed objects, removed features, new requirements), and say so in the release notes.

## 5. Validating: which tags, how to read the report

```bash
splunk-appinspect inspect dist/acme_widget-1.0.0.tgz --mode precert --included-tags cloud --max-messages all
```

| Destination | Tag |
|---|---|
| Splunkbase | `cloud` |
| Splunk Cloud private app, Victoria | `private_victoria` |
| Splunk Cloud private app, Classic | `private_classic` |
| Checks that will start failing | `future` |

- **MUST** Zero failures and zero errors. For a Cloud private app also zero manual checks, or the install needs Splunk Support. [src: cloud-private-apps]
- **MUST** Treat `future_failure` as a deadline: about three months after a check is announced it fails. [src: cloudvetting]
- **MUST** Confirm with the AppInspect API before release; it runs checks the CLI does not have. [src: ai-guide]
- **SHOULD** Read every warning once and record why the remaining ones are acceptable; warnings on vendored libraries (thread or process use in an SDK, for example) are expected.
- **INFO** A clean report is not a security review. What AppInspect does not look at: [cloud-requirements.md](cloud-requirements.md) section 9.

Commands, exit codes and the API flow: [testing-and-ci.md](testing-and-ci.md) section 8.

## 6. Splunkbase

| Requirement | Detail |
|---|---|
| Package | `.tgz`, `.tar.gz` or `.spl`; one root folder; above 200 MB needs a justification; only files the app needs |
| `app.conf` | `[launcher] description`, `author`, `version`; `[package] id` unique on Splunkbase and equal to the root folder; `[ui] label` 5 to 80 characters |
| Name | `<Company or brand> <solution> (App | Add-on | Connector) [for <technology>]`; equal to `[ui] label`; not starting with "Splunk" |
| Icon and screenshot | `static/appIcon.png`, 36 x 36 PNG, capital I; `static/appIcon_2x.png` 72 x 72 for high-resolution displays; screenshot 623 x 350 PNG |
| Content | no `local/` content, no compiled Python, no hidden files, scripts and executables only in `bin/`, binary content that is what it claims to be, no hard-coded paths, no plain-text credentials, no sensitive host names or addresses |
| Documentation | README with version support, requirements, installation, configuration, troubleshooting, how to run; in English; external data sources documented; support contact |
| Behaviour | runs on every Splunk version it claims; no privilege manipulation, no destructive commands |

[src: splunkbase-std] [src: naming] [src: create-app]

- **INFO** Submission: Splunkbase > Submit an app, accept the developer agreement, enter the listing information, upload (AppInspect runs with the `cloud` tag and decides the Cloud compatibility label), add release notes and compatibility, publish. A Splunkbase API (v2) covers the same steps for automation. [src: splunkbase-submit] [src: splunkbase-api]
- **SHOULD** State in the listing where each component is installed (search head, indexer, forwarder), what the app sends to external services, and which Splunk and Python versions were tested.
- **MUST** For a public app leave `[package] check_for_updates` at its default so users learn about new versions; set it to false for private apps (`check_for_updates_disabled`). [src: ai-catalog]

## 7. Splunk Cloud private apps

- **MUST** The uploader has the `sc_admin` role; the package is at most 128 MB, has no static dependencies, and its AppInspect report shows 0 failures, 0 errors, 0 manual checks. [src: cloud-private-apps]
- **INFO** Victoria: Apps > Manage Apps > Install app from file (or Uploaded Apps > Upload App), sign in with splunk.com credentials for vetting, wait for Approved, then Install. Classic: the same upload for search heads; anything needing the Inputs Data Manager or a premium search head is a Support request. The stack's Experience is shown under Support & Services > About. [src: cloud-private] [src: cloud-private-apps]
- **INFO** Automation through the Admin Config Service, for a stack on Victoria:

```bash
# two different tokens: the AppInspect token from api.splunk.com and a JWT of the Cloud stack
curl -X POST "https://admin.splunk.com/$STACK/adminconfig/v2/apps/victoria" \
  --header "X-Splunk-Authorization: $APPINSPECT_TOKEN" \
  --header "Authorization: Bearer $STACK_JWT" \
  --header "ACS-Legal-Ack: Y" \
  --data-binary "@dist/acme_widget-1.0.0.tgz"
curl "https://admin.splunk.com/$STACK/adminconfig/v2/apps/victoria/acme_widget" --header "Authorization: Bearer $STACK_JWT"
```

  The response status is `installed` or `uploaded` (still installing; the describe call answers 404 until it finishes). `ACS-Legal-Ack: Y` is the caller's acknowledgement of Splunk's terms for unsupported apps, so a person must have agreed to it. Classic uses `POST .../adminconfig/v2/apps` with the package as a form field. Keep both tokens in a secret store. [src: acs-apps]
- **MUST** Remember where the app lands: on Victoria on every search head. Ship inputs, scheduled searches and acceleration disabled ([deployment-topology.md](deployment-topology.md) section 5).
- **INFO** Uninstall or downgrade: private apps can be uninstalled in app management; installing an older version means uninstalling first. [src: cloud-private] [src: cloud-private-apps]

## 8. Enterprise distribution

Single instance: Apps > Manage Apps > Install app from file, or `splunk install app <package>`. Search head cluster: unpack under `$SPLUNK_HOME/etc/shcluster/apps/` on the deployer and push the bundle. Indexer cluster: `manager-apps` on the cluster manager. Forwarders: the deployment server. Never copy an app onto cluster members by hand. Details: [deployment-topology.md](deployment-topology.md).

## 9. Releasing an update

- **MUST** An upgrade replaces `default/` and keeps `local/`. Do not rename what users may have overridden or what holds their data: conf files and stanzas, saved searches, sourcetypes, KV Store collections, credential realms and names, roles and capabilities. [src: anatomy]
- **MUST** On Splunk Cloud an upgrade does not replace an existing lookup file. Ship changed reference data under a new name or populate it with a search. [src: cloud-private-apps]
- **MUST** Run the upgrade test ([testing-and-ci.md](testing-and-ci.md) section 7) and write release notes: what changed, what the administrator must do, what was removed, known issues.
- **SHOULD** Re-check vendored dependencies for known vulnerabilities and update the SDK and UCC versions at each release; AppInspect enforces minimum versions for both and tightens them over time. [src: gold] [src: ai-whatsnew]
- **SHOULD** Tag the release in version control and keep the exact package that was published, with its checksum.
- **MUST** Compare the new package with the previous one before release: `python3 scripts/lint_app.py <new> --previous <old>` lists every stanza, view, lookup and collection that disappeared (REL001). Each is a removal for someone: keep it, or disable it for one release first and say so in the release notes. [src: upstream-ko]
- **MUST** When an add-on replaces another or changes how it collects, the release notes say whether checkpoints carry over or start again, whether the old and new inputs may run side by side, and whether sourcetype or index changed. [src: upstream-lifecycle]
- **SHOULD** Document what removing the app leaves behind: indexed data, objects in users' private directories, collections, credentials, roles, and apps that depend on it. [src: upstream-lifecycle]
- **MUST** Back every compatibility statement ("works with Splunk X") with a test on that release. A passed AppInspect run is neither a Cloud approval nor a completed installation. [src: upstream-lifecycle]

## 10. Release checklist

1. `version` and `build` raised in `app.conf` (and `app.manifest`); release notes written.
2. `default/` and `default.meta` complete; no `local/`, no secrets, no development switches; `is_configured = false`.
3. Dependencies vendored for the target platform and reviewed for vulnerabilities.
4. `lint_app.py` clean; unit tests pass.
5. Package built with `package_app.py`; `lint_app.py` on the package clean.
6. AppInspect CLI with the destination's tag: no failures or errors; `future` reviewed; AppInspect API confirms.
7. Fresh install and upgrade tested on the oldest and newest supported Splunk version; security review done.
8. README and listing updated: versions, tiers, external services, support contact.
9. Package archived with its checksum; release tagged.

## 11. Sources

| Tag | Source |
|---|---|
| package-apps | https://dev.splunk.com/enterprise/docs/releaseapps/packageapps |
| slim-guide | https://dev.splunk.com/enterprise/docs/releaseapps/packageapps/packagingtoolkit |
| slim-cli | https://dev.splunk.com/enterprise/reference/packagingtoolkit/packagingtoolkitcli |
| manifest | https://dev.splunk.com/enterprise/reference/packagingtoolkit/pkgtoolkitappmanifest |
| splunk-cli | Admin Manual, "Administrative CLI commands" (help.splunk.com) |
| ucc-cmds | https://splunk.github.io/addonfactory-ucc-generator/commands/ |
| anatomy | https://dev.splunk.com/enterprise/docs/developapps/createapps/appanatomy |
| create-app | https://dev.splunk.com/enterprise/docs/developapps/createapps |
| app-conf-spec | https://help.splunk.com/en/splunk-enterprise/administer/admin-manual/10.4/configuration-file-reference/10.4.1-configuration-file-reference/app.conf |
| ai-guide | https://dev.splunk.com/enterprise/docs/developapps/testvalidate/appinspect |
| ai-catalog | https://dev.splunk.com/enterprise/reference/appinspect/appinspectcheck |
| ai-whatsnew | https://dev.splunk.com/enterprise/docs/relnotes/relnotes-appinspectcli/whatsnew |
| cloudready | https://dev.splunk.com/enterprise/docs/planapps/cloudready |
| cloudvetting | https://dev.splunk.com/enterprise/docs/releaseapps/cloudvetting |
| cloud-private | https://dev.splunk.com/enterprise/docs/releaseapps/manageprivatecloud |
| cloud-private-apps | https://help.splunk.com/en/splunk-cloud-platform/administer/admin-manual/10.5.2605/manage-apps-and-add-ons-in-splunk-cloud-platform/manage-private-apps-on-your-splunk-cloud-platform-deployment |
| acs-apps | https://help.splunk.com/en/splunk-cloud-platform/administer/admin-config-service-manual/10.8/administer-splunk-cloud-platform-using-the-admin-config-service-acs-api/manage-private-apps-in-splunk-cloud-platform |
| splunkbase-std | https://dev.splunk.com/enterprise/docs/releaseapps/splunkbase/approvalcriteria |
| splunkbase-submit | https://dev.splunk.com/enterprise/docs/releaseapps/splunkbase/submit-splunkbase-apps |
| splunkbase-api | https://dev.splunk.com/enterprise/docs/releaseapps/splunkbase/use-splunkbase-api |
| naming | https://dev.splunk.com/enterprise/docs/releaseapps/splunkbase/namingguidelines |
| gold | https://dev.splunk.com/enterprise/docs/planapps/splunk-add-on-gold-standard/add-on-pillars |
| upstream-ko, upstream-lifecycle | Splunk agent skills `knowledge-object-governance` and `app-and-add-on-lifecycle-advisor` (Apache-2.0, commit 0b73ff9); statements of those skills, not official documentation |

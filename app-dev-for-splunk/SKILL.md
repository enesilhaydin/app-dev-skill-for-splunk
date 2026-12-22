---
name: app-dev-for-splunk
license: Apache-2.0. Complete terms in LICENSE.txt. Not affiliated with or endorsed by Splunk.
description: Build, review, debug, secure, test, package and release Splunk apps and add-ons for Splunk Enterprise and Splunk Cloud. Covers app structure (app.conf, default.meta, conf files), Python extension points (modular and scripted inputs, custom search commands, REST endpoints, alert actions), KV Store, setup pages, Simple XML and Dashboard Studio dashboards, knowledge objects and CIM, the UCC add-on framework, MCP tools and splunklib.ai, AppInspect and Cloud vetting, Splunkbase release, and security review and security testing of apps. Use this skill whenever the user creates, changes, reviews, audits or troubleshoots anything that lives inside a Splunk app or add-on (TA), asks why an app component does not load or work, wants AppInspect or Cloud vetting to pass, or asks what is required, recommended or forbidden in Splunk app development, even when they mention only one file such as props.conf, restmap.conf, inputs.conf or globalConfig.json.
---

# App development for Splunk

This skill carries what Splunk's documentation, AppInspect's source, Splunk's security advisories and test runs say about building an app that installs, works, passes vetting and does not open a hole in the instance it runs on. `SKILL.md` is the map; the detail is in `references/`, and four scripts in `scripts/` do the mechanical parts.

It covers the whole life of an app: planning, scaffolding, writing each component, static checks, tests, security review, packaging, validation, release and upgrades. It is not about writing searches for an investigation or operating a Splunk deployment, except where an app's own searches and deployment are concerned.

## How to work

These habits matter more than any single rule, because they are what the rules have in common.

1. **Splunk fails silently, so prove things.** A conf file that parses is not a feature that works: a command with an underscore in its name is accepted and can never be called; a REST stanza missing one key answers 404; a wrong-case `export` is ignored without a word. After writing a component, check it the way its reference file's "Verify" section says, or say plainly that it has not been run.
2. **AppInspect is necessary and far from sufficient.** In a test for this skill, a package with clear-text credentials, an unauthenticated REST endpoint, `eval`, `pickle.loads`, `shell=True` and unfiltered dashboard tokens got no finding for any of them from the AppInspect CLI. Passing vetting means the package follows platform rules. Whether the app works and whether it is safe are separate questions with separate checks.
3. **Read the reference before writing the component.** Each extension point has a few non-obvious requirements that are cheap to follow up front and slow to debug afterwards. Load the files the task needs, not all of them.
4. **Build for Splunk Cloud unless told otherwise.** Cloud rules (no shell, HTTPS only, nothing outside the app directory, everything configurable through the UI) cost little on Enterprise and keep the app portable. Relax them only on the user's decision, and say what was relaxed.
5. **Least privilege everywhere.** An app's code runs as the Splunk service account and its endpoints are open to every role unless restricted. Act with the caller's rights, put a capability on every endpoint, keep secrets in `storage/passwords` only.
6. **Version facts expire.** Supported Python versions, SDK and UCC minimums and AppInspect checks change several times a year. Do not state what is "latest"; read it from the instance or the live source (`references/sources.md` section 11), and prefer the live source when it disagrees with this skill.
7. **Do not invent settings.** Every key in a conf file comes from a `.conf.spec`; an unknown key is ignored silently. When unsure, check the spec page or `splunk btool check`, not memory.
8. **Say what was verified.** End every piece of work with what was run and its result, what could not be run here (most often: anything needing a live instance), and what the user should check.

## Establish the context first

Ask only for what the request and the code do not already answer, in one message. These decide most of what follows:

| Question | Why it matters |
|---|---|
| Splunk Enterprise, Splunk Cloud (Victoria or Classic), or both? | Cloud forbids whole classes of things and decides the AppInspect tag |
| Which Splunk versions must be supported? | Decides the Python version and therefore the SDK major version |
| Single instance, distributed, search head cluster, forwarders? | Decides where each part runs and how state must be stored |
| Splunkbase, private app, or internal only? | Decides vetting, naming, documentation and update checks |
| What goes in, what comes out, which external systems and credentials? | Decides the extension points and the security review |
| New app or existing code? App or add-on, hand-built or UCC? | Decides between scaffolding and review; UCC generates much of an add-on |

When the user cannot be asked, or the answer would not change the work, do not wait: assume Cloud-compatible, distributed deployment possible, nothing enabled by default, app id in lowercase with underscores used as prefix for every object, and state the assumptions in the result.

## Workflow

Follow the steps that the task touches; a one-file fix does not need all ten, but it does need the check and the report.

1. **Plan.** Choose the extension points (table below) and where each runs (`references/deployment-topology.md`). Decide the Python version and SDK (`references/python-runtime.md`).
2. **Scaffold.** `python3 scripts/scaffold_app.py <parent_dir> --id acme_widget --label "Acme Widget" [--modinput NAME] [--command NAME] [--rest NAME] [--alert NAME] [--conf NAME] [--kvstore NAME]`. It writes a skeleton that already satisfies the structural rules; `--force` adds missing pieces to an existing app without overwriting. `--python` sets `python.required` (default `3.13`; pass `3.9,3.13` when the app must also run where the interpreter is Python 3.9, and then vendor `splunk-sdk<3`).
   For a UCC add-on skip the scaffold: `ucc-gen init` creates the source tree and `ucc-gen build` generates the app (`references/ucc-framework.md`); lint, package and validate the build output, not the source.
3. **Build** each component after reading its reference. Keep logic in plain functions that the Splunk entry point calls, so it can be unit-tested. Before writing code that handles credentials, network calls, files, processes or input from users and events, read the matching sections of `references/security.md`: the rules are cheaper to follow while writing than to retrofit at review.
4. **Lint.** `python3 scripts/lint_app.py <app>`: structure, conf mistakes, silent-failure patterns and security leads, with rule ids explained in `references/rules.md`. Fix errors; fix or explain warnings.
5. **Test.** Unit tests without Splunk, then the packaged app on a disposable instance, as admin and as an ordinary user (`references/testing-and-ci.md`). Starting a Splunk container accepts Splunk's licence terms: that is the user's decision.
6. **Security review.** Write against `references/security.md`; test with `references/security-testing.md`. Needed for every change to code, endpoints, input-driven dashboards or permissions.
7. **Package.** `python3 scripts/package_app.py <app> -o dist`, then lint the archive itself.
8. **Validate.** `splunk-appinspect inspect dist/<pkg>.tgz --mode precert --included-tags cloud` (or `private_victoria` / `private_classic`), then the AppInspect API before release. Many skipped checks mean a packaging failure is hiding the rest.
9. **Release.** Version and build raised, README and release notes current, fresh install and upgrade tested (`references/packaging-and-release.md`).
10. **Maintain.** An upgrade replaces `default/` and keeps `local/` and data: never rename what users may have overridden or what holds their data. Re-check dependencies and AppInspect at each release.

## Choosing extension points

| Need | Build | Read |
|---|---|---|
| Collect data from an API or system on a schedule, configured per instance | Modular input; a UCC add-on when there are accounts, several inputs, proxy settings | `inputs.md`, `ucc-framework.md` |
| Run one fixed script on an interval | Scripted input (prefer a modular input; restricted on Cloud) | `inputs.md` |
| Receive data pushed by a system | HTTP Event Collector token created by the administrator; the app ships parsing only | `data-onboarding.md` |
| Parse, timestamp, extract and normalise events | `props.conf`, `transforms.conf`, event types, tags, CIM mapping | `data-onboarding.md`, `knowledge-objects.md` |
| A new SPL command | Custom search command | `search-commands.md` |
| Enrich events from a table or another system | Lookup: CSV, KV Store or external | `knowledge-objects.md`, `kvstore.md` |
| Server-side logic for the UI or other systems | Custom REST endpoint | `rest-endpoints.md` |
| React when an alert fires | Custom alert action | `alert-actions.md` |
| Keep app state or records users edit | KV Store collection | `kvstore.md` |
| Take settings and credentials from the administrator | Setup page, or UCC configuration pages | `setup-pages.md`, `ucc-framework.md` |
| Show data | Simple XML or Dashboard Studio dashboards | `dashboards-and-ui.md` |
| Scheduled detections, reports, summaries | Saved searches, macros, data models | `knowledge-objects.md` |
| Offer app functions to AI agents, or use an LLM inside the app | MCP `tools.conf`, `splunklib.ai` | `ai-and-mcp.md` |

## Where to look

Paths are relative to `references/`. Each file states its purpose in the first lines and lists its contents, marks rules **MUST**, **SHOULD** or **INFO** with the reason, and ends with its sources; the component files also list silent failures and how to verify the result. The files are long: read the contents list at the top, then only the numbered sections the task needs.

| Task | File |
|---|---|
| Directory layout, `app.conf`, `default.meta`, custom conf files, `app.manifest`, naming | `app-structure.md` |
| Python version keys, SDK choice, vendoring libraries, logging | `python-runtime.md` |
| Modular and scripted inputs, checkpoints, credentials in inputs | `inputs.md` |
| Custom search commands | `search-commands.md` |
| Custom REST endpoints, capabilities, exposing to Splunk Web | `rest-endpoints.md` |
| Custom alert actions, adaptive response | `alert-actions.md` |
| KV Store collections, lookups on collections | `kvstore.md` |
| Setup pages, `is_configured`, writing settings and secrets from the browser | `setup-pages.md` |
| Simple XML, Dashboard Studio, tokens, custom JavaScript and CSS, navigation | `dashboards-and-ui.md` |
| Saved searches, alerts, macros, lookups, event types, tags, data models, search performance | `knowledge-objects.md` |
| Sourcetypes, parsing, index time and search time, CIM, add-on Gold Standard | `data-onboarding.md` |
| UCC add-ons: `globalConfig.json`, generated files, `solnlib`, build and package | `ucc-framework.md` |
| MCP tools, `splunklib.ai` agents, LLM safety | `ai-and-mcp.md` |
| Secure development rules: secrets, authorization, injection, dashboards, network, files, supply chain | `security.md` |
| Security review and penetration test of an app, auditing a third-party app, reporting findings | `security-testing.md` |
| What Splunk Cloud allows, forbids and vets; what AppInspect does not check | `cloud-requirements.md` |
| Which tier runs what, search head clusters, deployer, Cloud Victoria and Classic, upgrades | `deployment-topology.md` |
| Lint, unit tests, a disposable instance, pytest-splunk-addon, AppInspect CLI and API, CI | `testing-and-ci.md` |
| Building the archive, versioning, Splunkbase, private apps on Cloud, release checklist | `packaging-and-release.md` |
| Something does not load, run or show: symptoms, logs, `btool`, searches to run | `debugging.md` |
| Full audit of an existing app: scope, tools, inventory, review by dimension, consistency between files, report template | `app-audit.md` |
| Every rule on one page with what enforces it; lint rule ids | `rules.md` |
| Where a claim comes from, what could not be read, current versions and how to re-check | `sources.md`, `sources-consulted.tsv` |
| Updating this skill itself: what goes stale, where to look, what is worth adding, how to verify a change | `maintenance.md` |

## Rules that are never optional

The complete list with enforcement is `references/rules.md`. These are the ones whose violation is most common and most costly:

- **Ship `default/` and `metadata/default.meta` only.** `local/` and `local.meta` belong to the administrator; shipping them fails vetting and overwrites their changes.
- **Prefix every global name with the app id**: saved searches, macros, lookups, collections, roles, capabilities, REST paths, input schemes, conf files. Names are shared across the instance and the first one wins.
- **Set `python.required` and `python.version = python3` on every Python extension point**, and vendor every dependency inside the app. Splunk does not provide `splunklib`, and the SDK's major version must match the interpreter.
- **Secrets live in `storage/passwords` and nowhere else**: not in conf files, code, defaults, URLs, command lines, SPL, logs, events, KV Store, lookups or checkpoints.
- **Every custom REST endpoint has a capability**, keeps `requireAuthentication = true` and acts with the caller's session. Without a capability every role can call it.
- **TLS verification stays on, traffic is HTTPS**, with no fallback and no "disable verification" switch that defaults to off.
- **Nothing from a user, an event or a remote system reaches a shell, `eval`, a deserialiser, a file path, SPL or HTML without validation and the right quoting.**
- **Dashboard tokens are filtered**: `|s` into SPL, default or `|h` into HTML, `|u` into URLs; never `|n` on anything that can be influenced. Simple XML carries `version="1.1"`.
- **Inputs, scheduled searches that cost resources and data model acceleration ship disabled**; scheduled searches have time bounds; no real-time searches; no `index=*`.
- **A custom conf file comes with a spec file, a reload trigger and search-head-cluster replication.**
- **Search command names are letters and digits only**, with `chunked = true`.
- **State that every search head needs goes through REST-backed storage** (conf endpoints, KV Store, `storage/passwords`); a local file exists on one member only.
- **The app stays inside its directory**, its log file and its checkpoint directory, and never escalates privileges.
- **Each release raises `version` and `build`** and renames nothing that users rely on.

When the user asks for something a rule forbids, explain what breaks and offer the compliant way. Platform rules (Cloud restrictions on an Enterprise-only internal app) can be relaxed on their decision, stated in the result. The security rules above are not relaxed; build the safe variant.

## When something does not work

Start from the symptom, not from the code. `references/debugging.md` has the method, where each kind of error is logged and the general symptom tables; each component file ends with its own. The most frequent causes:

| Symptom | First things to check |
|---|---|
| "Unknown search command" | Underscore or hyphen in the name; `filename` mismatch; not exported from the app |
| Custom REST endpoint answers 404 | `scripttype = persist` without `script`; handler not in an `[admin:...]` `members` list; works on 8089 but not exposed in `web.conf` (both causes are often present together, so check both); 405 means the method is missing in `[expose:...]` |
| Modular input type does not appear | Spec stanza without `://`; script name differs from the scheme; Python keys missing on the scheme stanza |
| `ModuleNotFoundError` for `splunklib` or another library | Not vendored; `sys.path` set after the import; SDK 3.x on Python 3.9 |
| Object invisible from other apps | `export` missing in `default.meta`, or not lowercase |
| Works on one search head cluster member only | Conf file not in `conf_replication_include`; state kept in a local file |
| Restart demanded after saving settings | No `reload.<conf> = simple` trigger |
| Setup page keeps coming back | `is_configured` never written, or written without reloading the app |
| Events duplicated or missing after a restart | Checkpoint not written atomically, or not read |
| Field extractions absent | Stanza does not match the sourcetype; search-time settings not on the search head, index-time settings not on the parsing tier |
| JavaScript or CSS change not visible | `build` not raised; browser and Splunk Web cache |
| AppInspect report is mostly "skipped" | One packaging failure (often a hidden file) stops the other checks |

## Security gate

Before calling any app ready, answer these with evidence. Each "no" or "not checked" goes into the report.

1. Does `lint_app.py --only sec` show no errors, with every warning examined?
2. Can a role without the app's capability call any custom endpoint, read any stored secret, or change another user's data? (`security-testing.md` section 6)
3. After every flow was exercised with canary secrets at debug level, is the canary absent from logs, conf files, KV Store, events and process arguments? (section 7)
4. Does every input that reaches SPL, HTML, a shell, a path, a URL or a deserialiser survive the probes of section 5?
5. Does every outbound connection refuse a bad certificate?
6. Are the bundled libraries free of known vulnerabilities, and is every binary of known origin?
7. Does the app act with more rights than its caller anywhere, and if so, can the caller steer it?

Security testing is done on the user's own app, on a disposable instance, with harmless markers instead of destructive payloads.

## Bundled scripts

All four need only the standard library and run on Python 3.9 or later (the linter's check for unvendored imports is complete from Python 3.10). Run them from the skill directory or by absolute path; none executes code from the app it inspects.

| Script | Use | Limits |
|---|---|---|
| `scripts/scaffold_app.py` | Create a compliant skeleton with the chosen components | Generated stubs are starting points: the modular input collects nothing until its logic is written. With `--force` on an existing app it creates missing files only; for a conf file that already exists it prints the stanzas to add and changes nothing |
| `scripts/lint_app.py` | Static preflight over a directory or a package: `--target cloud|enterprise` (default `cloud`, which treats Cloud and Splunkbase rules as errors), `--only pkg,app,meta,conf,ext,ui,sec,compat`, `--json`, `--strict`, `--previous <old package>` to list what disappeared since the last release | Pattern-based: findings are leads, absence of findings is not proof; it does not replace AppInspect, and it reads AppleDouble debris out of a package instead of stopping at it |
| `scripts/package_app.py` | Deterministic archive without debris, with correct modes and a verified single root: `-o`, `--ext`, `--exclude`, `--dry-run` | Does not vendor dependencies or build UI bundles |
| `scripts/appinspect_catalog.py` | Print the live AppInspect check catalogue: `--grep`, `--group`, `--tag`, `--names-only`; `--diff` lists the checks added or removed since the skill was last revised | Needs network access to dev.splunk.com |

AppInspect itself is not bundled: `pip install splunk-appinspect` (needs `libmagic`), or run it as an MCP server with `uvx "splunk-appinspect[mcp]" mcp-server`.

## Reviewing an existing app

For "scan my app", "what is wrong with it", "is it ready", or any request to audit a whole app, load `references/app-audit.md` and follow it: it fixes which copy is audited, runs the tools, takes an inventory, walks fifteen dimensions (from packaging to code quality, security, operability and documentation), checks the files against each other, and ends in a report that states what was covered and what was not. The short form below is for reviewing a single change or component.

1. Run `lint_app.py` on the directory or the package, and read `app.conf`, `default.meta` and the file listing before anything else.
2. Inventory the extension points and, for each, read the matching reference file's rules and silent failures.
3. Review against `references/rules.md` section by section; for security use `security-testing.md` sections 3 to 9. For an app from someone else, section 9 comes first: do not install or run it before reading it.
4. Report findings ordered by severity, each with location, the rule broken, evidence and the fix:

```text
[MUST] default/restmap.conf:12  REST endpoint without capability (rules.md section 7)
       Evidence: [script:acme_widget_rest_status] has no capability line; lint SEC013
       Fix:      capability = acme_widget_access, defined in authorize.conf and assigned to a role
```

5. Separate what was confirmed from what is only suspected, and list what was not reviewed.

## Reporting the result

Close with a short, factual summary: what was created or changed (paths), what was run and what it showed (lint, tests, AppInspect, with numbers), what was not verified and why, the assumptions made, and the decisions left to the user. Do not describe an app as working or secure on the strength of static checks alone.

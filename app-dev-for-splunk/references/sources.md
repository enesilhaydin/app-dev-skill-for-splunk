# Sources

Where the content of this skill comes from, how far each source can be trusted, what could not be read, and how to check a claim again. Load this when someone asks "who says so", when a rule here disagrees with what an instance does, or when the skill is being updated.

All research was done on 2026-12-21. Splunk changes its rules several times a year: AppInspect checks, minimum SDK and UCC versions, supported Python versions and Cloud limits are the parts most likely to be out of date first.

## Contents
1. How sources are used
2. Source classes
3. Splunk documentation by topic
4. Splunk's own agent skills
5. Packages and repositories inspected
6. Security advisories
7. Third-party material
8. Tests run for this skill
9. Where sources disagreed
10. What could not be read
11. Version snapshot and how to re-check
12. The pages consulted

## 1. How sources are used

- Every reference file ends with a Sources table. A tag in the text, `[src: tag]`, resolves in the table of the same file.
- The text of this skill is original. Splunk's documentation is cited and, where the exact wording matters, quoted in short phrases; it is not copied. The AppInspect check catalogue is not shipped either: `scripts/appinspect_catalog.py` reads the live page on demand, so it cannot go stale inside the skill.
- Three tags mark what is not Splunk's own statement: `skill-tests` (measured here, section 8), `upstream-app-builder` and `upstream-setup` (Splunk's agent skills, section 4), and `inference` (a conclusion drawn from sourced facts, stated as such).
- A rule without a tag is engineering judgement of the skill author. Rules marked **MUST** either carry a tag or name the check that enforces them.

## 2. Source classes

| Class | Examples | Weight |
|---|---|---|
| Specification | `*.conf.spec` pages in the Configuration file reference; AppInspect source | What the software does. Wins over prose when they disagree |
| Splunk developer and product documentation | dev.splunk.com, help.splunk.com | Authoritative, sometimes behind the software (section 9) |
| Splunk tooling documentation and repositories | UCC, solnlib, pytest-splunk-addon, docker-splunk, SDK, splunk-app-examples | Authoritative for the tool's own behaviour |
| Splunk security advisories | advisory.splunk.com | Facts about past vulnerabilities; the lessons drawn are this skill's |
| Splunk agent skills | github.com/splunk/splunk-agent-skills | Field experience written by Splunk; several version claims were stale and were re-checked |
| Splunk Lantern, Splunk blog | Gold Standard methodology, dashboard security posts | Guidance, not requirements |
| Third parties | Security vendors' write-ups, individual notes | Background on attacks; never the only basis of a rule |
| Own tests | Section 8 | Shows what the tools do today on one configuration |

## 3. Splunk documentation by topic

Roots only; the single pages are in the Sources table of each reference file and in `sources-consulted.tsv`. Version numbers in help.splunk.com paths are the versions that were read; newer versions of the same page exist or will.

| Topic | Read |
|---|---|
| App lifecycle, anatomy, properties, permissions, file precedence | `dev.splunk.com/enterprise/docs/lifecycle`, `/developapps/createapps` (5 pages), `/developapps/manageknowledge` (16 pages: custom conf files, KV Store, secret storage and its REST, Python and RBAC pages, setup pages, permissions, bulletins, asset caching, custom inputs) |
| Python compatibility | `dev.splunk.com/enterprise/docs/developapps/python-compatibility` (3 pages) |
| Extension points | `dev.splunk.com/enterprise/docs/devtools/customsearchcommands` (6), `/customrestendpoints` (4), `/customalertactions` (5), `/externallookups`, `/customworkflowactions`, `/python` (SDK, 4), `/splunkmcp` (4), `/enterprisesecurity` (adaptive response) |
| Modular inputs | `help.splunk.com/en/splunk-enterprise/developing-views-and-apps-for-splunk-web/10.4/modular-inputs` (5 pages) |
| Dashboards | `help.splunk.com/.../simple-xml-dashboards` (6: reference, tokens, jQuery updates), `.../dashboard-studio` (7), `dev.splunk.com/enterprise/docs/developapps/visualizedata` (8), `dev.splunk.com/enterprise/reference/dashboardnav` |
| Configuration file reference | `help.splunk.com/en/splunk-enterprise/administer/admin-manual/10.4/configuration-file-reference/10.4.1-configuration-file-reference/<name>.conf`: app, default.meta, inputs, props, transforms, commands, restmap, web, web-features, alert_actions, savedsearches, collections, authorize, server, limits, passwords, macros, eventtypes, tags, datamodels, indexes and others (29 pages of the Admin Manual in total) |
| Knowledge objects, search, alerting | Knowledge Manager Manual (6), Search Manual (2), SPL search reference (4), Alerting Manual (3), Reporting Manual, CIM manual 8.6 and 8.7 (3) |
| Planning, data, Gold Standard | `dev.splunk.com/enterprise/docs/planapps` (`gatherreqs`, `understanddata`, `cloudready`, `splunk-add-on-gold-standard` 4 pages), Splunk supported add-ons manuals (5), `lantern.splunk.com` Gold Standard and add-on pages (6 readable) |
| Testing and validation | `dev.splunk.com/enterprise/docs/developapps/testvalidate` (8: AppInspect guide, CLI, API, security best practices), `/reference/appinspect/` (check catalogue, CLI reference, tag reference, API endpoint reference), AppInspect CLI release notes (3) |
| Packaging and release | `dev.splunk.com/enterprise/docs/releaseapps` (`packageapps` 2, `manifest`, `cloudvetting`, `manageprivatecloud`, `deploymentarchitecture`, `upgradereadiness`, `splunkbase` 11 pages), `/reference/packagingtoolkit` (3), `/reference/splunkbase` (2) |
| Splunk Cloud | Admin Manual for Splunk Cloud Platform (4: private apps and app management), Admin Config Service manual (5), service terms, validated architectures, REST API reference 10.2.2510 and 10.4.2604 |
| Deployment | Distributed Search manual (4: deployer, replication), Managing indexers, Distributed Deployment manual, Updating your deployment, Install and upgrade, Troubleshooting manual (2: btool, logs), release notes (2) |
| Security | Securing Splunk Enterprise 9.4 and 10.2 (3: SPL safeguards, capabilities, secure passwords across servers), Dashboards Trusted Domains List and neighbouring admin pages (4, versions 9.4 and 10.4), `dev.splunk.com/.../customsearchcommands/securityresponsibilities`, `/developapps/testvalidate/securitybestpractices`, Splunk blog on Simple XML external content |
| Add-on tooling | `splunk.github.io/addonfactory-ucc-generator` (34 pages), `/addonfactory-solutions-library-python` (10), `/pytest-splunk-addon` (11), `/eventgen` (2) |

## 4. Splunk's own agent skills

Repository `https://github.com/splunk/splunk-agent-skills`, Apache License 2.0, commit `0b73ff9` of 2026-12-14, 41 skills. The Splunkbase listing pages `https://splunkbase.splunk.com/skills` and `https://splunkbase.splunk.com/skill/splunk-app-builder` describe the same material and were read as well.

Read in full:

| Skill | Files |
|---|---|
| `skills/splunk-app-builder` | `SKILL.md`; `references/`: `app-anatomy.md`, `community.md`, `debugging.md`, `dev-loop.md`, `doc-urls.md`, `exporting.md`, `ext-custom-viz.md`, `ext-dashboards.md`, `ext-modular-inputs.md`, `ext-rest-endpoints.md`, `ext-search-commands.md`, `interview.md`, `llm-agents.md`, `security.md`, `versions-and-setup.md` |
| `skills/splunk-setup-page-builder` | `SKILL.md`, `references/appinspect-checklist.md`, `references/setup-page.js` |

What was taken, always marked `upstream-app-builder` or `upstream-setup`: silent-failure patterns observed on real instances (a command name with an underscore, `export = SYSTEM`, a persistent REST stanza without `script`, a spec stanza without `://`), the principle that a passing AppInspect run is not evidence that an app works, and the structure of a setup page. The JavaScript in `setup-pages.md` is adapted from `setup-page.js` (rewritten for this skill's naming, with an existence check before each write); the Apache 2.0 licence permits this with attribution, which this section and the file's Sources table give.

What was not taken on trust: the upstream skill names Enterprise 10.4 as the current line and gives SDK and tool versions as of its writing. Those were re-measured (section 11) and the skill avoids "latest" claims altogether.

A second pass on 2026-12-22 compared this skill with the sibling skills that touch app content: `splunk-dashboard-converter`, `custom-visualization-builder`, `data-model-and-search-acceleration`, `knowledge-object-governance`, `ingestion-pipeline-design`, `alerting-and-notable-workflows` and `report-authoring-specialist`. Rules taken from them are tagged with the skill they come from (for example `converter-upstream`) and remain that skill's claim unless the reference says it was reproduced: the Dashboard Studio traps, the custom visualization files, `summariesonly`, `nullQueue` and metadata rewrites, alert suppression consistency, and the comparison with the previous release. The remaining skills in the repository were not read. Worth using alongside this one: `custom-visualization-builder`, `splunk-dashboard-converter`, `field-extraction-and-cim-mapping`, `data-source-onboarding-advisor`, `search-performance-optimizer`, `splunk-cloud-admin-copilot`.

## 5. Packages and repositories inspected

| Item | Version read | Licence as published | What was read |
|---|---|---|---|
| `splunk-appinspect` (PyPI) | 4.4.1 | Metadata says "Proprietary"; the wheel ships an Apache 2.0 `LICENSE` file | Unpacked wheel: `default_checks/` (version floors for the Python SDK, JavaScript SDK, `httplib2`, UCC, Add-on Builder; accepted reload triggers; Python version checks for inputs, commands and REST), tag definitions, CLI |
| `splunk-sdk` (PyPI, `github.com/splunk/splunk-sdk-python`) | 3.0.2 | Apache 2.0 | `README.md`, `CHANGELOG.md`, `pyproject.toml`, release notes, `splunklib/ai/README.md` (branch `develop`), `splunklib/client.py` |
| `splunk-add-on-ucc-framework` | 6.6.1 | Apache 2.0 | Documentation site, repository README, `schema/schema.json`, test add-on tree |
| `solnlib` | 8.2.2 | Apache 2.0 | Documentation site, README |
| `splunktaucclib` | 8.2.0 | Apache 2.0 | README (no documentation site found) |
| `pytest-splunk-addon` | 8.0.0 | Apache 2.0 | Documentation site |
| `splunk-packaging-toolkit` | 1.2.8 | Splunk software licence | PyPI metadata; CLI reference on dev.splunk.com |
| `github.com/splunk/docker-splunk` | branch `develop` | not checked | README, `docs/SETUP.md` and neighbours; image tags on Docker Hub |
| `github.com/splunk/splunk-app-examples` | branch `master` | not checked | Tree listing; `custom_alert_actions/slack_alerts`, `setup_pages` |
| `github.com/splunk/appinspect-cli-action`, `appinspect-api-action` | `main` | not checked | `README.md`, `action.yml` |
| `github.com/splunk/SUIT-setup-page-example`, `SUIT-example-for-kv-store` | `main` | not checked | README |

Nothing from these packages is bundled with the skill. `scripts/scaffold_app.py` writes its own templates; the user's app vendors the SDK itself.

## 6. Security advisories

Archive `https://advisory.splunk.com/advisories` (341 entries from 2021 to 2026 at the time of reading); each advisory is at `https://advisory.splunk.com/advisories/SVD-YYYY-NNNN`.

Read in full: SVD-2022-0604, SVD-2023-0209, SVD-2023-0213, SVD-2023-0608, SVD-2023-0610, SVD-2024-0110, SVD-2024-0111, SVD-2024-0703, SVD-2024-0705, SVD-2024-1205, SVD-2025-0301, SVD-2025-0302, SVD-2025-0307, SVD-2025-1105, SVD-2025-1210, SVD-2026-0403, SVD-2026-0407, SVD-2026-0614, SVD-2026-0703, SVD-2026-0808.

Known from the archive list only (title, date, product): the other `svd-` tags used in `security.md` and `security-testing.md`. The skill cites advisory ids and not CVE numbers: some CVE identifiers in the 2026 archive have an unusual format, and an advisory id is what the URL is built from.

## 7. Third-party material

| Source | Kind | Used for |
|---|---|---|
| `kabaneridev.gitbook.io/pentesting-notes/.../splunk-attacks` | Individual notes | Installing an app is code execution as the Splunk service account |
| `github.com/FDlucifer/SplunkWhisperer2` (fork of Clément Notin's tool) | Individual repository | Management port plus credentials gives code execution through an app |
| `sonicwall.com/blog/splunk-remote-code-execution-cve-2023-46214` | Vendor blog | Background on the XSLT upload vulnerability |
| `research.kudelskisecurity.com/2024/10/16/splunk-enterprise-multiple-vulnerabilities-for-rce` | Vendor research | Background; skimmed, not relied on |
| `research.splunk.com` (one removed detection) | Splunk Threat Research | Background |
| `blog.scrt.ch/2023/01/03/getting-started-with-splunkui`, `npmjs.com` (`@splunk/create`) | Blog, registry | Looked at for the UI toolkit; skimmed, not the basis of any rule |
| `aplura.com/assets/pdf/appdev_cheatsheet.pdf` (Splunk application development cheat sheet) | Consultancy PDF | Not read: a PDF whose text was not extracted |

| `lantern.splunk.com` "Using best practices for developing Splunk apps", "Understanding commonly used extension points" | Splunk Lantern (Splunk, not product documentation) | No access to other apps' directories; scripted alerts as the old model |
| `community.splunk.com` "Future-Proof Your Splunk Apps: Python 3 Essentials" (2025-08-28) | Post by Splunk's developer advisory team | Python 3.9 as default from Enterprise 9.4; dependencies in `lib/`; no private `six` or `future` |
| `splunk.com` blog ".conf20 session Q&A: your custom search command questions answered" (2021) | Splunk blog | `required_fields` in the `getinfo` exchange (then confirmed in the SDK source) |
| `splunk.com` bulletin "Supplementary security advisory for Splunk apps and add-ons" (2021-12-14) | Splunk bulletin | AppInspect fails apps with a vulnerable Log4j 2 |
| `ksconf.readthedocs.io`, PyPI `ksconf` 0.13.10 | Community tool (Apache licence) | Named as an optional conf syntax checker and commit hook; not tried |
| `github.com/tsnaketech/splunk-skills` (10 skills, two lint scripts) | Individual repository, no licence file found | Leads only. Its structural checks for Dashboard Studio definitions were rewritten from the definition format itself (dangling references are wrong by construction). Not adopted: its statement that encrypted fields need `passSystemAuth`, which would add a privilege escalation, and its Python 3.7 statement for Splunk Cloud, which contradicts the compatibility page |
| Other skills and rule files found by search (`grandcamel/splunk-assistant-skills`, `dd-Splunk/splunkbase-skill`, a `.cursorrules` of an MCP server) | Individual repositories | Read; operations or tooling, nothing about building apps |

No published security review checklist for Splunk apps was found. AppInspect and the advisory archive are the nearest things, which is why `security-testing.md` builds its test plan from the advisories.

## 8. Tests run for this skill

Run on 2026-12-21 on macOS with Python 3.13 and AppInspect CLI 4.4.1. No Splunk instance was used: nothing here was verified against a running Splunk Enterprise or Splunk Cloud stack.

| Test | Result |
|---|---|
| `scaffold_app.py` with every component (modular input, search command, REST endpoint, alert action, custom conf, KV collection) | 33 files created |
| `lint_app.py` on that app with `splunk-sdk` 3.0.2 vendored | 0 errors, 0 warnings, 2 info |
| `package_app.py` on that app | 86 files, single root, modes 644/755 verified; lint on the package clean |
| AppInspect CLI, `--mode precert --included-tags cloud`, on that package | 0 errors, 0 failures, 0 future failures; 5 informational warnings; 150 checks passed, 92 not applicable, 1 skipped (no `app.manifest`) |
| AppInspect CLI on the same package with `--included-tags private_victoria` and with `private_classic` | 0 errors, 0 failures, 0 future failures, no manual checks; the same 5 informational warnings; 147 and 148 checks passed |
| The four scripts on Python 3.9.6 and 3.13.5: scaffold, lint, package, lint of the package | Same results on both; two packages built from separate copies with the same `SOURCE_DATE_EPOCH` are byte-identical |
| The same app with defects injected | `lint_app.py`: 30 errors, 13 warnings, 4 info, every injected defect found |
| AppInspect CLI on the defective app, packed by hand | First run: 2 packaging failures and 236 checks skipped because of one `.DS_Store`. Second run without it: 16 failures, 8 warnings |
| Defects AppInspect CLI did not report | Clear-text password and API key in a custom conf; `requireAuthentication = false`, no capability, `passSystemAuth = true`; `eval`, `pickle.loads`, `shell=True`, `os.system`; session key in a log call; `index=*`; command name with an underscore; `export = SYSTEM`; spec stanza without `://`; `|n` and unfiltered tokens, `<iframe>`, hyphenated id in dashboards; `innerHTML` and `eval` in JavaScript |

Two trial runs of the skill, each starting from nothing but the skill and a user request:

| Task | Result |
|---|---|
| Build an add-on that polls a REST API with a bearer token, for Cloud Victoria and an Enterprise 9.4 search head cluster | A UCC 6.6.1 add-on with `splunk-sdk` 2.1.1 pinned. Checked afterwards by the skill author: `lint_app.py` on the package 0 errors and 0 warnings; AppInspect CLI with `cloud` and with `private_victoria` 0 errors, 0 failures, 11 warnings |
| Find out why a custom REST endpoint answers 404 from a dashboard | Both causes found and fixed (`script` missing on a persistent stanza, no `[expose:...]` in `web.conf`), capability added |

What the trials changed in the skill: the UCC traps in `ucc-framework.md` sections 2, 4, 5, 11 and 15 (each reproduced afterwards with separate builds: one valid config per table layout, `validators` on an `index` entity, `supportedPythonVersion`, the `[launcher]` crash with exit code 0, `check_for_updates`, `pip` missing under `uvx`), the event-time rules in `inputs.md` section 5, the 404 guidance in `rest-endpoints.md` section 8, and three linter changes (EXT024 as a warning when browser code calls an unexposed endpoint, PKG017 for macOS binaries, no id check inside HTML panels). One claim from a trial did not hold and was not adopted: the example `globalConfig.json` in `ucc-framework.md` does pass the UCC validator.

Later checks, 2026-12-22:

| Test | Result |
|---|---|
| Benchmark of three tasks (audit an app before release, build an API-polling add-on, find why an endpoint answers 404), each run once with the skill and once without, graded blind against 30 assertions | With the skill 30 of 30; without it 22 of 30. The gap was largest on the 404 task (7 of 7 against 2 of 7). One run per configuration, so the numbers show direction, not variance |
| Audits of a real, privately developed add-on (two releases), done with the skill alone | The linter aborted on a stray macOS entry at the archive root, buried 17 real errors under 67 reports of macOS debris, and took `reload.passwords` for a secret. Reading found what no tool reported: endpoints acting with the system token for any caller, a stored token sent to a URL from the request, searches that empty their own lookup on zero results. Each became a fix, a rule or a paragraph in `app-audit.md`, and a case in the regression tests |
| AppInspect CLI 4.4.1 on that add-on, and its source | `conf_replication_include.passwords` and `reload.passwords` pass. The source shows why: the server.conf check accepts any `conf_replication_include.*`, the trigger check allow-lists `passwords.conf` and fails another Splunk conf only when its type is exported. The linter's CONF004 and APP007 were corrected to match |
| Comparison of the 261 AppInspect check names with the references | 144 named; the rest covered by a rule under another name, mirrored in the linter's `compat` group, or listed in `testing-and-ci.md` as AppInspect-only |
| Second audit of the same add-on at its latest release, compared with AppInspect on a clean rebuild | AppInspect and the linter agreed on the four vetting failures. The linter was stricter than AppInspect on scheduled searches that start with a generating command (corrected), gave one line number for the same token in four panels (corrected), and missed scheduled searches that ship enabled, menu entries for views the app does not ship, `sort` without a count and state changes that answer to GET. The first three became rules EXT062, UI013 and EXT082; the last is a review rule in `rest-endpoints.md` |
| Regression suite (`tests/run_tests.py` in the source repository) | 45 checks pass on Python 3.9.6 and 3.13.5 |

Not run: the AppInspect API (needs a splunk.com account); anything on a live instance (search head cluster behaviour, Cloud installs, upgrade behaviour are from documentation). The two trials had no baseline run without the skill, so they show that the skill can be followed, not how much it improves on no skill.

## 9. Where sources disagreed

| Subject | Disagreement | What the skill says |
|---|---|---|
| `python.version` and `python.required` | The 10.4.1 specs deprecate `python.version`; several developer pages still require it; AppInspect checks both | Set both on every Python extension point |
| Default Python per Splunk version | Release notes, `server.conf` spec and the compatibility page describe 3.9 and 3.13 differently per version | Declare `python.required`, test on each version, and read the interpreter on the instance (`splunk cmd python3 --version`) |
| "Latest" Splunk Enterprise | Splunk's agent skill says 10.4; Docker Hub carried 10.6 images, the Cloud documentation went up to 10.9 | No "latest" claims; pin and test the versions the app supports |
| `edit_storage_passwords` | The capability table, the `authorize.conf` spec and the developer guide describe read access differently | Reading a secret needs `list_storage_passwords`; treat `edit_` as write only |
| Name of a stored credential in URLs | `realm:user` in one example, `realm:user:` in another | Always `realm:user:`, URL-encoded |
| Risky command list | Differs between documentation versions | The list of the 9.4 page, with a note that it grows |
| `[credential:...]` in `app.conf` | The spec allows a clear-text password; vetting rejects secrets in conf files | Never use it |
| Where `collections.conf` lives | `transforms.conf` spec says `local/`; developer guide ships `default/` | `default/collections.conf` |
| `supported_themes` | One sentence allows `light` only, another `dark` and `light` | Not relied on |
| What AppInspect checks | The catalogue lists configuration and packaging checks; no source-level checks for dangerous Python or JavaScript appear, and the test in section 8 confirms it for the CLI | `lint_app.py` and a manual review cover the gap |
| AppInspect licence | Package metadata: "Proprietary"; bundled file: Apache 2.0 | Reported as found; nothing from AppInspect is redistributed |
| Source code for binaries | Often repeated as a Splunkbase requirement; the approval criteria only say that binary content must be what it claims to be | Keeping the source is a SHOULD, not a MUST |
| Legacy `docs.splunk.com` URLs | Redirect to a start page instead of the document | help.splunk.com equivalents are cited |
| Reload triggers and replication for Splunk's own conf files | The AppInspect catalogue says `reload.<conf>` must not name a non-custom conf; the check's source allow-lists `passwords.conf`, and fails others only when the object type is exported | `reload.passwords` is accepted; other Splunk confs are a warning, an error when exported |
| Where vendored libraries go | A Splunk developer advisory post: `lib/`, "not /bin"; Splunk's examples and many apps: `bin/lib`; UCC: `lib/` | Both work and pass AppInspect 4.4.1; `lib/` preferred for a new hand-written app |
| Order of `TRANSFORMS-<class>` and `SEDCMD-<class>` settings | Practitioners: alphabetical by class name; the spec defines only the order inside one list | Put dependent transforms into one list |

## 10. What could not be read

If one of these matters for a task, open it in a browser and paste the text; the skill makes no claim that depends on them.

| Source | Problem | What it would add |
|---|---|---|
| `splunkui.splunk.com` (Splunk UI Toolkit: overview, `@splunk/create`) | JavaScript-only site, no text without a browser | Where a React build lands inside an app and how a page is registered as a view |
| Two Lantern pages (UI Toolkit applications; post-process searches) | Redirect to sign-in | UI Toolkit practice |
| `splunk.com` blog: HTML dashboards deprecation; Dashboard Studio custom visualisations | HTTP 403 | Dates of the deprecation; the newer visualisation framework |
| Splunk Community threads on token filters and on injection in dashboards | HTTP 403 | Practitioner examples |
| ACS CLI pages for private apps and Splunkbase apps | HTTP 404 at the guessed paths | Exact `acs apps install` flags (the ACS REST API is documented in `packaging-and-release.md`) |
| `dev.splunk.com/.../kvstore/usingconfigurationfiles` | Empty page shell | Official wording on `collections.conf`; the spec page was used instead |
| Legacy `docs.splunk.com` pages (Passwords, Web-featuresconf, Wheretoinstall, Sourcetypes, DashboardjQuery, pipeline parameters) | Redirect to a start page | Replaced by help.splunk.com pages where found |
| Huntress "Beware of Traitorware", HackTricks "Splunk LPE and Persistence", `splunksecrets` on PyPI, Clément Notin's original SplunkWhisperer2 post | Refused, not found, or not opened | Attack background |
| Aplura's application development cheat sheet (PDF) | Stored as PDF bytes, text not extracted | A practitioner's checklist to compare against `rules.md` |
| Never located | An official page on alert action error logging (`sendmodalert`), on where a modular input runs in a search head cluster, on lookup behaviour during an on-premises app upgrade, on `btool check` syntax, on `appIcon_2x.png` | Those statements in the skill rest on Splunk's agent skill, the spec files or common practice, and are labelled accordingly |

## 11. Version snapshot and how to re-check

| Item | Value on 2026-12-21 | Re-check |
|---|---|---|
| `splunk-sdk` | 3.0.2, requires Python 3.13 or later; 3.0.0 removed `ResultsReader` and `six` and added `splunklib.ai` | `https://pypi.org/pypi/splunk-sdk/json` |
| `splunk-appinspect` | 4.4.1, requires Python 3.8 or later; 261 checks, 254 tagged `cloud` | `https://pypi.org/pypi/splunk-appinspect/json`; `python3 scripts/appinspect_catalog.py --names-only` |
| AppInspect floors | Python SDK 2.0.2 (warning below 3.0.0), `httplib2` 0.19.1, JavaScript SDK 2.0.0, UCC 6.3.0, Add-on Builder 4.5.0 | Run AppInspect on the package |
| `splunk-add-on-ucc-framework` | 6.6.1 | `https://pypi.org/pypi/splunk-add-on-ucc-framework/json` |
| `solnlib`, `splunktaucclib` | 8.2.2, 8.2.0 | PyPI JSON |
| `pytest-splunk-addon` | 8.0.0 (Python 3.13); 7.x line for older Python | PyPI JSON |
| `splunk-packaging-toolkit` | 1.2.8 | PyPI JSON |
| Splunk Enterprise images | Maintained lines 9.4, 10.0, 10.2, 10.4, 10.6 | `https://hub.docker.com/r/splunk/splunk/tags` |
| Splunk's agent skills | Commit `0b73ff9` | `https://github.com/splunk/splunk-agent-skills` |

When a value here and the live source differ, the live source is right, and the reference file that states the old value should be corrected. The full procedure for bringing the skill up to date, including what is worth adding and how to verify a change, is in [maintenance.md](maintenance.md); `python3 scripts/appinspect_catalog.py --diff` shows which AppInspect checks appeared or disappeared since `appinspect-checks.snapshot.txt` was written.

## 12. The pages consulted

`sources-consulted.tsv` in this directory is the bibliography: 391 pages, of which 342 could be read. Columns: `url`, `topic` (the area the page was consulted for) and `read` (`yes`, or `no` with the reason: moved, not found, access refused, needs JavaScript, sign-in required). Nothing from those pages is reproduced in this skill; the list exists so that a statement can be traced and re-checked.

```bash
grep -i 'kvstore' references/sources-consulted.tsv | cut -f1,3        # which KV Store pages were read
awk -F'\t' '$3 != "yes"' references/sources-consulted.tsv | cut -f1,3  # everything that could not be read
```

Material read by other means is listed in sections 4 and 5 (cloned repository, unpacked wheel, package metadata and registry APIs).

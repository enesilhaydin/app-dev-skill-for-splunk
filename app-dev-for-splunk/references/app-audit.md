# Auditing an app

Load this when someone hands over an existing app or add-on and asks what is wrong with it, what is missing, or whether it is ready: "scan my app", "review this add-on", "is this ready for Splunkbase / Cloud", "audit everything". A quick review of one change does not need this file; a full audit does, because the value of an audit is in what it covers and in saying plainly what it did not.

An audit has three passes that find different things. Tools find what can be matched by a pattern. An inventory finds what the app is and what it touches. Reading finds what is wrong with the logic. Skipping the third pass is the usual way an audit looks complete and is not.

## Contents
1. Pin down what is being audited
2. Pass 1: tools
3. Pass 2: inventory
4. Pass 3: review by dimension
5. Consistency checks between files
6. What only reading the code finds
7. Severity and confidence
8. The report
9. Limits of an audit without an instance
10. After the audit
11. Sources

## 1. Pin down what is being audited

- **MUST** Establish which copy is the subject before running anything. Real projects have several: a working directory, older packages, a copy extracted from an instance, numbered archives. Compare `[launcher] version`, `[install] build` and modification dates, name the one you chose and why, and ask when two candidates could both be "the latest". An audit of the wrong version is worse than none.
- **MUST** Audit what ships. If a package exists, audit the package and note how it differs from the source tree (files only in one of them, debris, `local/`). If only a source tree exists, build the package first with `scripts/package_app.py --dry-run` to see what would ship.
- **MUST** Treat the material as someone's private code and, when it comes from an instance, as possibly containing live secrets (`local/`, `passwords.conf`, lookups, logs). Do not paste secrets into the report; say where they are. Do not send the code to outside services.
- **MUST** Record the target: Splunk Enterprise, Cloud Victoria, Cloud Classic or all; the Splunk versions; single instance, distributed or search head cluster; Splunkbase, private or internal. The same finding is a blocker for one target and a note for another. When the owner cannot be asked, audit for Splunk Cloud and say so.
- **SHOULD** For an app you did not write and do not trust, read [security-testing.md](security-testing.md) section 9 first. Do not install it and do not run its scripts.

## 2. Pass 1: tools

```bash
python3 scripts/lint_app.py <package or directory> --target cloud          # every group
python3 scripts/lint_app.py <package or directory> --json > lint.json      # to count and sort
splunk-appinspect inspect <package> --mode precert --included-tags cloud --max-messages all \
    --data-format json --output-file appinspect.json                        # when the tool is available
# repeat with --included-tags private_victoria (or private_classic) for a private Cloud app, and with
# --included-tags future to see what will start failing; the tags do not run the same checks
```

- **MUST** Run the linter on the package and, if they differ, on the source tree too. Record the linter's summary line and the AppInspect summary with the tool versions.
- **MUST** Treat every linter finding as a lead to confirm by opening the file, and report it under your own judgement of its severity. The rule ids are explained in [rules.md](rules.md).
- **MUST** Run AppInspect when it can be run, with the tag of the destination ([testing-and-ci.md](testing-and-ci.md) section 8). The linter mirrors the AppInspect checks that an author most often trips over and adds what AppInspect does not look at; it does not replace it. If AppInspect could not be run, the report says so in its first lines.
- **INFO** When a report shows few findings and many skipped checks, a packaging failure is hiding the rest. Extract the package into a scratch directory, rebuild it with `python3 scripts/package_app.py <extracted app dir> -o <scratch>` and run both tools again on the result. The report then names both packages: the one that was delivered (and why it fails as it is) and the rebuilt one the remaining findings come from.
- **INFO** One hidden file produces two packaging failures, and the second is misleading: next to "prohibited directories or files" AppInspect reports "a file or folder was found outside of the app ... OR ... does not have expected permission", naming the app folder. It is the same file, not a permission problem, and it goes away with it.
- **INFO** Read AppInspect warnings before counting them. Some checks match text, not meaning: in one audited app `check_for_insecure_http_calls_in_python` produced dozens of warnings for `.get(` calls on parsed responses, which are dictionary lookups, not HTTP calls. Open a sample of each warning group and report the group once with your verdict. The JSON output of the linter carries the totals under `counts`.

## 3. Pass 2: inventory

Write down what the app is before judging it. One line each:

| Question | Where to look |
|---|---|
| What is it for, and what does its README claim? | `README*`, `app.conf` description, navigation |
| Which extension points does it define? | `inputs.conf`, `README/inputs.conf.spec`, `commands.conf`, `restmap.conf`, `web.conf`, `alert_actions.conf`, `transforms.conf` (external lookups), `collections.conf`, `savedsearches.conf`, views |
| What runs without anyone clicking? | Enabled inputs, scheduled searches and their actions, accelerated data models, `[triggers]` |
| Where does data come from and where does it go? | Every URL, host and address in code and conf; indexes written; collections and lookups written; alert actions and outbound calls |
| With whose rights does each part run? | `passSystemAuth`, `passAuth`, `dispatchAs`, stored service accounts, capabilities and roles in `authorize.conf`, any use of `system_authtoken` in code. For each scheduled search: its owner (`nobody` when shipped in `default/`) and whether that owner can do what the search needs, above all reading `storage/passwords` through a command. This is the question most often left open without an instance: say so if it is |
| Who can reach each part? | `metadata/default.meta`, capabilities on REST stanzas, `[expose:...]`, command permissions |
| What does it bundle? | Vendored libraries with versions, binaries, JavaScript bundles, licences |
| What does it change for others? | `export = system` objects, global or loosely scoped stanzas in `props.conf` and `transforms.conf`, roles, `server.conf`, `limits.conf` |

The inventory goes into the report. It is also what makes gaps visible: a setup page with no handler, a collection nothing writes, a command registered twice.

## 4. Pass 3: review by dimension

Work through every row. For each, the report states one of: checked and clean, findings (listed), partly checked (why), not checked (why). No row is left out silently.

The references are long. For a row, read at least the sections "Silent failures and gotchas" and "Verify" of its reference, plus the section on the component the app really has; read the whole file when the row produces findings or the component is unfamiliar. [rules.md](rules.md) is the one page to have open throughout.

| Dimension | What to establish | Reference |
|---|---|---|
| Package and layout | One root, nothing from the developer's machine, modes, required files, size | [packaging-and-release.md](packaging-and-release.md), [app-structure.md](app-structure.md) |
| Identity and metadata | `app.conf` complete and consistent, version format, `default.meta` scope, naming and prefixes | [app-structure.md](app-structure.md) |
| Configuration files | Only allowed files and stanzas, no global side effects, custom conf with spec, trigger and replication | [app-structure.md](app-structure.md), [cloud-requirements.md](cloud-requirements.md) |
| Python runtime and dependencies | Version keys on every extension point, vendoring, SDK version against the interpreter, known vulnerabilities, binaries | [python-runtime.md](python-runtime.md) |
| Each extension point | The contract of that component: registration, script, protocol, permissions | [inputs.md](inputs.md), [search-commands.md](search-commands.md), [rest-endpoints.md](rest-endpoints.md), [alert-actions.md](alert-actions.md), [kvstore.md](kvstore.md), [setup-pages.md](setup-pages.md), [ucc-framework.md](ucc-framework.md) |
| Code quality and robustness | Section 6 | this file |
| Data | Sourcetype names, line breaking and timestamps, index choice left to the administrator, search-time versus index-time, CIM mapping | [data-onboarding.md](data-onboarding.md) |
| Searches and knowledge objects | Cost and schedule of everything scheduled, time bounds, acceleration, lookups and collections that grow without limit | [knowledge-objects.md](knowledge-objects.md) |
| Dashboards and UI | Version attribute, tokens, base searches, custom JavaScript, deprecated elements, behaviour for a non-admin | [dashboards-and-ui.md](dashboards-and-ui.md) |
| Security | Secrets, authorization, injection, outbound calls, files and processes, supply chain | [security.md](security.md), [security-testing.md](security-testing.md) sections 3 to 9 |
| Cloud readiness | What vetting will reject and what it will not notice | [cloud-requirements.md](cloud-requirements.md) |
| Deployment and upgrade | Which tier runs what, search head cluster behaviour, where state lives, what an upgrade keeps and breaks | [deployment-topology.md](deployment-topology.md) |
| Operability | A log file with rotation and useful messages, a way to see that collection works, error messages a user can act on, a configuration UI that explains itself, a documented uninstall | [debugging.md](debugging.md) |
| Documentation and release | README against reality, versioning, release notes, licences of bundled code, support contact | [packaging-and-release.md](packaging-and-release.md) |
| Tests and CI | Whether any exist, what they cover, whether the package build is repeatable | [testing-and-ci.md](testing-and-ci.md) |

## 5. Consistency checks between files

Most functional defects in a Splunk app are two files that disagree. Check each pair by hand; a linter sees only some of them.

| Left | Right | Typical defect |
|---|---|---|
| `commands.conf` stanza and `filename` | Script in `bin/`, class and decorator in it | Stanza name that cannot be invoked; two stanzas for one script; `chunked` not matching the protocol the script speaks |
| `restmap.conf` `match`, `handler`, `members` | Handler module and class; `web.conf` `pattern` and `methods`; the URLs the JavaScript calls | Endpoint registered but not exposed; method used but not listed; leftover stanza from a template |
| `README/inputs.conf.spec` | `default/inputs.conf`, script name, arguments the script reads | Parameter in the spec that the code never reads, or the reverse |
| Custom conf file | Its spec file, the keys the code reads, the keys the setup page writes, `[triggers]`, `server.conf` replication | A key written under one name and read under another; a default in code that differs from the default in the file |
| `collections.conf` | `transforms.conf` lookup definitions, fields the code writes, ACL stanza | Field list that does not match what is written; collection without definition |
| `savedsearches.conf` | Macros, lookups, commands, indexes and sourcetypes the searches use | A search that depends on something the app does not define |
| Navigation | View files | Menu entry for a view that does not exist; view that nothing links to |
| Views | Scripts and stylesheets in `appserver/static`, searches, tokens set and tokens used | Token used but never set; script file with a different case |
| `props.conf` sourcetypes | Sourcetypes the inputs and searches actually use | Parsing rules for a sourcetype nothing produces |
| `authorize.conf` capabilities and roles | Where the capability is required, who is given the role | Capability defined and never enforced, or enforced and never granted |
| `app.conf` version | `app.manifest`, README, archive name | Three different version numbers |
| README | What the app does | Features described that do not exist; setup steps that no longer match |

## 6. What only reading the code finds

Read every source file the author wrote: all of `bin/` outside vendored directories and all of `appserver/static` outside generated bundles. For each file ask:

- **Does every path through it end well?** Timeouts on every network call, bounded retries, a response that is not JSON, an empty page, a 401 in the middle of pagination, a partial write, a second instance starting while the first still runs.
- **Where does each input come from, and is that source trusted for what is done with it?** A request field that names an owner or a path, a setting a lower-privileged role can write and a privileged script reads, an event field rendered in the browser. Pattern matching does not see this; tracing the value does.
- **With whose rights does it act?** Session of the caller, or a system token, or a stored account. If more than the caller has: what limits what the caller can make it do?
- **What does it store, where, and for how long?** Checkpoints, caches, tokens held in memory or on disk, collections that only ever grow.
- **What does it log?** Enough to diagnose a failure, nothing that identifies a secret; a level that can be changed without editing code.
- **Is it written for the interpreter it will run on?** Syntax and library features against every version in `python.required`; code that assumes one platform.
- **What is dead?** Functions nothing calls, files nothing registers, settings nothing reads, endpoints nothing uses. Dead code in an app is attack surface that is still shipped and still reachable.
- **Does the same logic exist twice?** Two copies of a client or a validation routine drift apart; one of them is usually the one with the bug.

Patterns that pass every tool and that real audits keep finding:

- **A stored secret combined with a destination from the request.** A "test connection" or "check token" endpoint that takes the URL from the request body and, when no secret is supplied, uses the stored one, sends that secret to any host the caller names. Either test what the caller typed (their URL with their secret) or what is stored (stored URL with stored secret), never a mix; and require the capability that guards the settings.
- **The system token where the caller's would do.** Code that prefers `system_authtoken` over the session token performs every action as `splunk-system-user`. Without a capability check in front, each endpoint behind it is open to every role (`lint_app.py` SEC013).
- **State changes that answer to GET.** A handler that picks the action from the path and checks the method for one action only: every other action, including a delete, can be triggered by a link a logged-in user opens.
- **Request values placed into an upstream URL path** without encoding (`f"{base}/devices/{name}"`): a `../` or `?` in the value reaches another endpoint of the remote API with the app's credentials.
- **Errors returned verbatim**: a traceback, an upstream response body or an exception text in the response shows paths, versions and sometimes tokens to whoever calls (SEC021 is a lead).
- **Remote data rendered as HTML.** Values from the vendor's API are as untrusted as search results; an asset name containing markup runs in the analyst's browser if it is assigned to `innerHTML` unescaped.
- **Searches that can destroy what they maintain**: `outputlookup` replaces the whole lookup or collection, so a generating command that fails or returns nothing empties it, and a "backup" search then copies the empty state. Look for what happens on zero results; `outputlookup override_if_empty=false` keeps the previous content in that case (an argument of the command: confirm it in the search reference of the target version).
- **`stats ... by <field>` after `append`** where the field exists on only one side: the rows of the other side vanish without an error. The same for `join`, `lookup` and `eval` on a field name that one branch never produces.
- **A limit in code below the limit in configuration** (a page size guard, a hard-coded cap): the setting looks adjustable and silently is not.

A file that was not read is listed as not read. Size is not a reason to skip the author's own code; it is a reason to say how far the review got.

## 7. Severity and confidence

| Severity | Meaning | Examples |
|---|---|---|
| Blocker | The app does not install, a component cannot work, vetting will reject it, or anyone with a login can read secrets or run code | Package with stray root entries; command that cannot be invoked; endpoint without authentication; secret in a conf file |
| High | Works, and is unsafe, loses data, or harms the instance under realistic conditions | TLS verification off by default; duplicate collection on a search head cluster; scheduled search over all indexes every minute |
| Medium | Wrong in a way users will meet, or a rule broken that will bite at the next upgrade or review | Fields extracted twice; no reload trigger; unpinned dependency; token unfiltered in a search only admins reach |
| Low | Best practice not followed, little present harm | Missing `searchbnf.conf`; self-aliasing field alias; no icon |
| Note | Observation, question for the owner, or improvement | Dead code; a setting that could be removed |

- **MUST** Rate security findings by the least privileged role that can reach them, and state that role.
- **MUST** When the severity depends on the target, give both ("blocker for Splunk Cloud, high for Enterprise") and sort by the stricter one. Do not average them. A vetting failure is a blocker for every target that vets, even when the app runs fine today on an instance that does not.
- **MUST** Rate by effect in this app, not by the rule alone. A broken rule with no effect is low: a search command stanza that cannot be invoked is a blocker when it is the only way to reach the command, and a leftover to delete when a working stanza for the same script sits next to it.
- **MUST** Mark each finding as confirmed (seen in the file, reproduced, or reported by a tool and checked) or suspected (inferred; needs an instance or the owner to settle). Never present a suspicion as a fact, and never drop one because it could not be proven.
- **MUST** Give file and line, the evidence, why it matters in this app, and the specific fix. "Follow best practices" is not a fix.

## 8. The report

```text
# Audit of <app> <version> (<package or path>, built <date>)

## Verdict
Two or three sentences: ready or not for <target>, the number of blockers, the single most important thing.

## Scope and method
What was examined (which copy and why), target assumed, tools run with versions and their summary lines,
what was read in full, what was not examined and why.

## Inventory
The table of section 3, filled in.

## Findings
Most severe first: id, severity, confirmed or suspected, location, finding, why it matters, fix.
Blockers and high findings get all of that, as a table or as one short block each. Medium and below may
use a shorter form (id, location, finding, fix) when there are many.
Group repeated instances of one defect into one finding with all locations.

## Coverage
The table of section 4: every dimension with checked / findings / partly / not checked.

## What this audit cannot say
Everything that needs a running instance or the owner's knowledge (section 9).

## Recommended order of work
Blockers first; then what unblocks testing; then the rest in groups that can be released together.

## Appendix
Linter and AppInspect output, or where the files are.
```

- **MUST** Put the verdict first and keep it honest: an app with one blocker is not "nearly ready".
- **MUST** Report in the language the owner used, and keep identifiers, file names and settings exactly as they appear in the app.
- **SHOULD** Offer to fix after reporting, not while auditing. The owner asked what is wrong; changing files during an audit destroys the evidence and mixes two tasks.

## 9. Limits of an audit without an instance

Say this in the report, in these terms, whenever no instance was used:

- Nothing was executed. Whether inputs collect, commands return results, endpoints answer and dashboards display is inferred from the files.
- Behaviour that depends on the deployment was not observed: search head cluster replication, where an input actually runs on Cloud, what an upgrade does to existing settings and data.
- Authorization was read, not tested: no request was made as a low-privileged user.
- Secrets were looked for in the package, not in the logs and indexes of a running system.
- Performance was judged from the searches as written, not measured.

What would close the gap: a disposable instance with the package installed and configured ([testing-and-ci.md](testing-and-ci.md) sections 4 and 5), sample data, and the tests of [security-testing.md](security-testing.md) sections 5 to 7.

## 10. After the audit

- **SHOULD** Turn every confirmed finding that a pattern can detect into a check that runs in CI, so the same defect cannot return.
- **SHOULD** Re-run both tools on the fixed package and repeat the consistency checks of section 5 for every file that changed.
- **INFO** A defect the linter missed in a real app is a defect in the linter. Add the rule, add a fixture that triggers it, and note it; this file and `scripts/lint_app.py` were extended that way.

## 11. Sources

The method is this skill's own. Its parts rest on the files it points to: the rules in [rules.md](rules.md), the security test plan in [security-testing.md](security-testing.md) (built from Splunk's security advisories), the vetting rules in [cloud-requirements.md](cloud-requirements.md), and the comparison of AppInspect with a deliberately broken app recorded in [sources.md](sources.md) section 8. The consistency pairs of section 5 and several linter rules come from auditing a real add-on that was not written with this skill.

# App Development Skill for Splunk

An agent skill (the `SKILL.md` format) for building, reviewing and releasing apps and add-ons for use with Splunk® Enterprise and Splunk® Cloud Platform: the procedures, the rules that are never optional, the traps that pass every tool, and scripts that check an app before Splunk does.

Unofficial. Not affiliated with, sponsored by or endorsed by Splunk LLC or Cisco. Splunk's own skills live at [splunk/splunk-agent-skills](https://github.com/splunk/splunk-agent-skills); this one can be used next to them.

## What it covers

| Area | Where |
|---|---|
| App anatomy, `app.conf`, `default.meta`, custom conf files | `references/app-structure.md` |
| Python runtime, SDK choice, vendoring | `references/python-runtime.md` |
| Modular inputs, custom search commands, REST endpoints, alert actions, KV Store, setup pages | one reference each |
| Dashboards (Simple XML, Dashboard Studio), knowledge objects, data onboarding | `references/dashboards-and-ui.md`, `knowledge-objects.md`, `data-onboarding.md` |
| UCC add-ons | `references/ucc-framework.md` |
| Secure development and security testing | `references/security.md`, `security-testing.md` |
| Splunk Cloud requirements, AppInspect, deployment topology | `references/cloud-requirements.md`, `testing-and-ci.md`, `deployment-topology.md` |
| Full audit of an existing app, with a report template | `references/app-audit.md` |
| Every rule on one page, with what enforces it | `references/rules.md` |
| Where each claim comes from | `references/sources.md` |

## Scripts

Standard library only, Python 3.9 or later. None of them executes code from the app it inspects.

```bash
python3 app-dev-for-splunk/scripts/scaffold_app.py ./work --id acme_widget --label "Acme Widget" --modinput events --rest status
python3 app-dev-for-splunk/scripts/lint_app.py ./work/acme_widget            # or a .tgz / .spl package
python3 app-dev-for-splunk/scripts/lint_app.py new.tgz --previous old.tgz    # what an upgrade would break
python3 app-dev-for-splunk/scripts/package_app.py ./work/acme_widget -o dist
python3 app-dev-for-splunk/scripts/appinspect_catalog.py --grep python       # current AppInspect checks
```

`lint_app.py` is a preflight, not a replacement for AppInspect. It mirrors the checks authors trip over most and adds what AppInspect does not look at: clear-text secrets in conf files, REST endpoints open to every role, unfiltered dashboard tokens, search command names that can never be invoked, and more. Rule ids are explained in `references/rules.md`.

## Install

The skill is the `app-dev-for-splunk/` folder.

- Claude Code, for yourself: copy it to `~/.claude/skills/app-dev-for-splunk/`.
- Claude Code, for one project: copy it to `.claude/skills/app-dev-for-splunk/` in that project.
- Other hosts that read `SKILL.md` skills: add the folder (or a zip of it) the way that host expects.

The `evals/` subfolder holds the test cases and is not needed at run time.

## Repository layout

```text
app-dev-for-splunk/           the skill
  SKILL.md                entry point: workflow, routing table, rules that are never optional
  references/             one file per topic, loaded on demand
  scripts/                scaffold, lint, package, AppInspect catalogue
  evals/                  test cases with fixtures (deliberately broken apps)
tests/run_tests.py        regression tests for the scripts
```

## Tests

```bash
python3 tests/run_tests.py        # standard library only; run it on Python 3.9 and on a current version
```

## Limits

- The rules were checked against documentation, spec files, the AppInspect CLI and its source, and builds with UCC. Nothing was verified on a running Splunk instance; the references say where a statement is an inference.
- Versions move. `references/sources.md` section 11 records what the skill was checked against, and `references/maintenance.md` describes how to bring it up to date.
- A clean lint and a clean AppInspect report do not show that an app works or that it is secure. `references/app-audit.md` and `references/security-testing.md` describe what reading and testing still have to do.

## Contributing

Read `app-dev-for-splunk/references/maintenance.md` first. In short: every statement needs a source or a test, text is written in our own words and cites where it comes from, a new lint rule comes with a test case, and `python3 tests/run_tests.py` passes before a change is done.

## Licence and notices

Copyright 2026 Enes Aydın. Apache License 2.0, see [LICENSE](LICENSE) and [NOTICE](NOTICE). The setup page JavaScript is adapted from Splunk's agent skills (Apache 2.0); details are in NOTICE. No Splunk documentation is redistributed: the references state the rules in their own words and cite the source by URL.

Splunk, Splunk>, and Turn Data Into Doing are trademarks or registered trademarks of Splunk LLC in the United States and other countries. All other brand names, product names, or trademarks belong to their respective owners.

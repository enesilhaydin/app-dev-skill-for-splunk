#!/usr/bin/env python3
"""Regression tests for the scripts of the app-dev-for-splunk skill.

Usage:
    python3 tests/run_tests.py            # run everything with the current interpreter
    python3 tests/run_tests.py -v         # also print the rule ids each case produced

Standard library only. Every case builds its input in a temporary directory, runs the
scripts as a user would (as subprocesses) and compares the rule ids of the findings.
Add a case here whenever a rule is added or a false positive is fixed: a rule without
a case can be broken by the next change without anyone noticing.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "app-dev-for-splunk" / "scripts"
EVALS = ROOT / "app-dev-for-splunk" / "evals"
VERBOSE = "-v" in sys.argv[1:]
RESULTS: list[tuple[str, bool, str]] = []


def run(script: str, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-B", str(SCRIPTS / script), *map(str, args)],
                          capture_output=True, text=True, env={**os.environ, **(env or {})})


def lint(target: Path, *extra: str) -> dict:
    proc = run("lint_app.py", target, "--json", *extra)
    try:
        return json.loads(proc.stdout)
    except ValueError:
        raise AssertionError(f"lint_app.py printed no JSON for {target}: {proc.stderr.strip()[:300]}")


def rules(report: dict, severity: str | None = None) -> set:
    return {f["rule"] for f in report["findings"] if severity is None or f["severity"] == severity}


def check(name: str, condition: bool, detail: str = "") -> None:
    RESULTS.append((name, bool(condition), detail))
    print(("ok    " if condition else "FAIL  ") + name + (f"\n        {detail}" if detail and not condition else ""))


def scaffold(parent: Path, app_id: str = "acme_widget") -> Path:
    proc = run("scaffold_app.py", parent, "--id", app_id, "--label", "Acme Widget", "--author", "Example",
               "--description", "Test app", "--modinput", "events", "--command", "score", "--rest", "status",
               "--alert", "notify", "--conf", "settings", "--kvstore", "state")
    assert proc.returncode == 0, proc.stderr
    return parent / app_id


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def append(path: Path, text: str) -> None:
    write(path, (path.read_text(encoding="utf-8") if path.exists() else "") + text)


def tar_of(directory: Path, out: Path, extra_members: dict | None = None) -> Path:
    """Plain tar of a directory, the way a careless build would make it, plus raw extra members."""
    with tarfile.open(out, "w:gz") as tar:
        tar.add(directory, arcname=directory.name)
        for name, data in (extra_members or {}).items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return out


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="splunk-skill-tests-"))
    try:
        # 1. a scaffolded app is clean apart from the SDK it tells the user to vendor
        app = scaffold(work / "clean")
        report = lint(app)
        check("scaffold: no errors", not rules(report, "error"), str(sorted(rules(report, "error"))))
        check("scaffold: only the 'vendor the SDK' warning", rules(report, "warn") <= {"EXT075"}, str(sorted(rules(report, "warn"))))

        # 2. packaging gives one root, no debris, and a byte-identical archive for the same inputs
        env = {"SOURCE_DATE_EPOCH": "1766275200"}
        first = run("package_app.py", app, "-o", work / "dist1", env=env)
        copy = Path(shutil.copytree(app, work / "copy" / app.name))
        second = run("package_app.py", copy, "-o", work / "dist2", env=env)
        packages = sorted((work / "dist1").glob("*.tgz")) + sorted((work / "dist2").glob("*.tgz"))
        check("package: built twice", first.returncode == 0 and second.returncode == 0 and len(packages) == 2, first.stderr + second.stderr)
        if len(packages) == 2:
            with tarfile.open(packages[0]) as tar:
                names = tar.getnames()
            check("package: single root, no hidden files or bytecode",
                  {n.split("/")[0] for n in names} == {"acme_widget"} and not any(
                      "/." in n or "__pycache__" in n or n.endswith(".pyc") or "/local/" in n for n in names))
            digests = {hashlib.sha256(p.read_bytes()).hexdigest() for p in packages}
            check("package: reproducible with SOURCE_DATE_EPOCH", len(digests) == 1)
            check("package: lint of the archive finds nothing but the missing SDK", rules(lint(packages[0]), "error") <= {"EXT075"})

        # 3. the fixture apps of the evals keep producing the findings they were built to produce
        audit = lint(EVALS / "audit-app-before-release" / "files" / "acme_widget")
        expected = {"APP003", "APP006", "APP007", "CONF005", "CONF008", "CONF010", "EXT001", "EXT010", "EXT040", "EXT060",
                    "EXT063", "EXT065", "META002", "PKG014", "SEC001", "SEC002", "SEC003", "SEC005", "SEC013", "UI002",
                    "UI005", "UI006", "EXT075", "PKG002", "SEC004", "SEC008", "SEC011", "SEC012"}
        check("audit fixture: every injected defect is reported", expected <= rules(audit), str(sorted(expected - rules(audit))))
        fleet = lint(EVALS / "rest-endpoint-returns-404" / "files" / "fleetnotes")
        check("404 fixture: both causes and the missing capability", {"EXT021", "EXT024", "SEC013", "EXT001"} <= rules(fleet),
              str(sorted(rules(fleet))))
        check("404 fixture: HTML ids inside an <html> panel are not Simple XML ids", "UI006" not in rules(fleet))

        # 4. rules mirrored from AppInspect and from Splunk's other skills
        compat = Path(shutil.copytree(app, work / "compat" / app.name))
        append(compat / "default" / "server.conf", "\n[shclustering]\nconf_replication_include.passwords = true\n")
        append(compat / "default" / "authorize.conf", "\n[role_o11y_admin]\n\n[role_admin]\ngrantableRoles = admin\n")
        write(compat / "default" / "authentication.conf", "[saml-x]\nsignedAssertion = false\n")
        write(compat / "default" / "outputs.conf", "[sslConfig]\nsslVersions = tls1.0, tls1.2\n")
        write(compat / "default" / "savedsearches.conf",
              "[T1]\nsearch = index=main | findtypes\nenableSched = 1\ncron_schedule = 3 * * * *\ndispatch.earliest_time = -1h\n"
              "dispatch.latest_time = now\nalert.suppress.period = 1h\nalert.suppress.fields = user\nauto_summarize = 1\n")
        append(compat / "default" / "transforms.conf", "\n[acme_drop]\nREGEX = debug\nDEST_KEY = queue\nFORMAT = nullQueue\n")
        write(compat / "default" / "visualizations.conf", "[missing_viz]\nlabel = X\n")
        write(compat / "default" / "props.conf",
              "[source::...widget*.log*]\nsourcetype = x\n\n[acme:json]\nINDEXED_EXTRACTIONS = json\nKV_MODE = auto\n")
        append(compat / "default" / "acme_widget_settings.conf", "\n[tls]\nssl_verify = 0\n")
        write(compat / "default" / "data" / "ui" / "views" / "acme_widget_old.xml",
              '<dashboard version="1.1"><label>Old</label><row grouping="2"><panel><single>'
              "<searchString>index=main</searchString></single></panel></row></dashboard>\n")
        write(compat / "default" / "data" / "ui" / "views" / "acme_widget_studio.xml",
              '<dashboard version="2"><label>S</label><definition><![CDATA[{"title":"t",'
              '"dataSources":{"ds_a!":{"type":"ds.search","name":"E","options":{"query":"index=main | stats count"}}},'
              '"inputs":{"i1":{"type":"input.dropdown","options":{"token":"t","items":[{"label":"All","value":""}]}}},'
              '"expressions":{"conditions":{"c_x":{"name":"Show","value":"$t$ == \\"a\\""},"c_y":{"name":"Y","value":"$isSet(\\"t\\")"}}},'
              '"visualizations":{"v1":{"type":"splunk.table","showConditions":["Show"],"title":"$eval:missing$"}},'
              '"layout":{"type":"grid","structure":[]}}]]></definition></dashboard>\n')
        found = rules(lint(compat))
        expected = {"CONF004", "CONF006", "CONF015", "SEC002", "EXT067", "EXT069", "EXT079", "CONF017", "EXT078", "CONF014",
                    "UI011", "UI012"}
        check("mirrored rules fire", expected <= found, str(sorted(expected - found)))

        # 5. a package made with a careless macOS tar is still linted, not abandoned at the first stray file
        dirty = tar_of(app, work / "dirty.tgz", {"._acme_widget": b"\x00\x05\x16\x07Mac OS X",
                                                  "acme_widget/default/._app.conf": b"\x00\x05\x16\x07Mac OS X"})
        report = lint(dirty)
        check("AppleDouble package: reported once as PKG018 and the rest is still checked",
              "PKG018" in rules(report) and "CONF001" not in rules(report) and len(report["findings"]) > 1, str(sorted(rules(report))))

        # 6. comparison with the previous release
        newer = Path(shutil.copytree(app, work / "newer" / app.name))
        write(newer / "default" / "macros.conf", "")
        (newer / "default" / "data" / "ui" / "views" / "acme_widget_overview.xml").unlink()
        report = lint(newer, "--previous", str(app))
        check("--previous: removed stanzas and views, unchanged version", {"REL001", "REL002"} <= rules(report), str(sorted(rules(report))))

        # 7. an SDK vendored outside bin/lib is found, and its version is judged
        vendored = Path(shutil.copytree(app, work / "vendored" / app.name))
        write(vendored / "bin" / "vendor" / "splunklib" / "__init__.py", "__version_info__ = (1, 6, 0)\n")
        report = lint(vendored)
        messages = " ".join(f["message"] for f in report["findings"] if f["rule"] == "EXT075")
        check("SDK under bin/vendor: recognised as vendored", "splunklib" not in messages, messages[:200])
        check("SDK under bin/vendor: old version is an error", "SEC019" in rules(report, "error"), str(sorted(rules(report, "error"))))

        # 8. things that are not secrets and not defects
        quiet = Path(shutil.copytree(app, work / "quiet" / app.name))
        append(quiet / "default" / "app.conf", "reload.passwords = simple\n")
        secret_hits = [f for f in lint(quiet)["findings"] if f["rule"] == "SEC001"]
        check("a reload trigger whose name contains 'passwords' is not a secret", not secret_hits, str(secret_hits)[:200])
        check("reload.passwords is accepted (AppInspect allow-lists passwords.conf)",
              not [f for f in lint(quiet)["findings"] if f["rule"] == "APP007"])
        append(quiet / "default" / "app.conf", "reload.props = simple\n")
        hits = [f["severity"] for f in lint(quiet)["findings"] if f["rule"] == "APP007"]
        check("a reload trigger for another Splunk conf is a warning while the type is not exported", hits == ["warn"], str(hits))
        append(quiet / "metadata" / "default.meta", "\n[props]\nexport = system\n")
        hits = [f["severity"] for f in lint(quiet)["findings"] if f["rule"] == "APP007"]
        check("... and an error once the type is exported", hits == ["error"], str(hits))
        write(quiet / "default" / "app.conf", (quiet / "default" / "app.conf").read_text().replace("build = 1", "build = <@- buildNumber @>"))
        hits = [f for f in lint(quiet)["findings"] if f["rule"] == "APP006" and f["severity"] != "info"]
        check("a build-number template placeholder is not an error", not [h for h in hits if "build" in h["message"] and "positive" in h["message"]])

        # 8b. time bounds: required for an event search, not for one that starts with a generating command
        timed = Path(shutil.copytree(app, work / "timed" / app.name))
        write(timed / "default" / "savedsearches.conf",
              "[Events]\nsearch = index=main sourcetype=x | stats count\nenableSched = 1\ncron_schedule = 7 * * * *\n\n"
              "[Lookup]\nsearch = | inputlookup acme_widget_state_lookup | stats count\nenableSched = 1\ncron_schedule = * * * * *\n")
        found = [(f["rule"], f["message"]) for f in lint(timed)["findings"] if f["rule"] in {"EXT060", "EXT061"}]
        check("event search without time bounds is reported", any(r == "EXT060" and "'Events'" in m for r, m in found), str(found)[:300])
        check("generating search needs no time bounds", not any(r == "EXT060" and "'Lookup'" in m for r, m in found), str(found)[:300])
        check("... and is still checked for its schedule", any(r == "EXT061" and "'Lookup'" in m for r, m in found), str(found)[:300])
        write(timed / "default" / "savedsearches.conf",
              "[Writes]\nsearch = index=main earliest=-1h | stats count by host | sort - count | outputlookup acme_widget_state_lookup\n\n"
              "[Shows]\nsearch = index=main earliest=-1h | stats count by host | sort - count\n\n"
              "[Bounded]\nsearch = index=main earliest=-1h | stats count by host | sort 0 - count | outputlookup acme_widget_state_lookup\n")
        sorts = {(f["severity"], f["message"].split(":")[0]) for f in lint(timed)["findings"] if f["rule"] == "EXT082"}
        check("sort without a count: warning before outputlookup, info otherwise, silent with 'sort 0'",
              sorts == {("warn", "Writes"), ("info", "Shows")}, str(sorted(sorts)))
        nav = timed / "default" / "data" / "ui" / "nav" / "default.xml"
        write(nav, nav.read_text().replace("</nav>", '  <view name="lookup_list" />\n  <view name="reports" />\n</nav>'))
        missing = [f["message"] for f in lint(timed)["findings"] if f["rule"] == "UI013"]
        check("navigation entry for a view the app does not ship", len(missing) == 1 and "lookup_list" in missing[0], str(missing)[:300])

        # 9. dangling references inside a Dashboard Studio definition
        studio = Path(shutil.copytree(app, work / "studio" / app.name))
        write(studio / "default" / "data" / "ui" / "views" / "acme_widget_refs.xml",
              '<dashboard version="2"><label>R</label><definition><![CDATA[{"title":"t",'
              '"dataSources":{"ds_base":{"type":"ds.search","options":{"query":"index=main earliest=-1h | stats count"}},'
              '"ds_loop":{"type":"ds.chain","options":{"extend":"ds_loop","query":"| head 1"}},'
              '"ds_orphan":{"type":"ds.chain","options":{"extend":"ds_gone","query":"| head 1"}},'
              '"ds_report":{"type":"ds.savedSearch","options":{}}},'
              '"inputs":{"input_a":{"type":"input.text","options":{"token":"a"}}},'
              '"visualizations":{"viz_ok":{"type":"splunk.table","dataSources":{"primary":"ds_base"}},'
              '"viz_bad":{"type":"splunk.table","dataSources":{"primary":"ds_missing"}}},'
              '"layout":{"type":"grid","globalInputs":["input_a","input_gone"],'
              '"structure":[{"item":"viz_ok","type":"block"},{"item":"viz_gone","type":"block"}]}}]]></definition></dashboard>\n')
        messages = [f["message"] for f in lint(studio)["findings"] if f["rule"] == "UI012"]
        for needle in ("ds_missing", "extends itself", "ds_gone", "without options.ref", "input_gone", "viz_gone"):
            check(f"Studio reference: {needle}", any(needle in m for m in messages), str(messages)[:300])
        check("Studio reference: valid references stay silent", not any("'viz_ok'" in m or "'ds_base'" in m or "'input_a'" in m for m in messages),
              str(messages)[:300])

        # 10. code that reaches into another app, and bundled Java archives
        reach = Path(shutil.copytree(app, work / "reach" / app.name))
        write(reach / "bin" / "acme_widget_paths.py",
              'import os\nOWN = os.path.join(os.environ["SPLUNK_HOME"], "etc/apps/acme_widget/lookups")\n'
              'OTHER = os.path.join(os.environ["SPLUNK_HOME"], "etc/apps/search/lookups/geo.csv")\n')
        hits = [f for f in lint(reach)["findings"] if f["rule"] == "EXT080"]
        check("path into another app is reported, the app's own path is not", len(hits) == 1 and "search" in hits[0]["message"], str(hits)[:300])
        java = Path(shutil.copytree(app, work / "java" / app.name))
        (java / "bin" / "java").mkdir(parents=True)
        with zipfile.ZipFile(java / "bin" / "java" / "log4j-core-2.14.1.jar", "w") as jar:
            jar.writestr("org/apache/logging/log4j/core/lookup/JndiLookup.class", b"\xca\xfe\xba\xbe")
        with zipfile.ZipFile(java / "bin" / "java" / "helper.jar", "w") as jar:
            jar.writestr("com/example/Helper.class", b"\xca\xfe\xba\xbe")
        found = [(f["severity"], f["file"]) for f in lint(java)["findings"] if f["rule"] == "SEC020"]
        check("vulnerable Log4j jar is an error, other jars are listed", ("error", "bin/java/log4j-core-2.14.1.jar") in found
              and ("info", "") in found and not any(s != "info" and "helper" in f for s, f in found), str(found))

        # 11. findings from the audit of a real app: line numbers per occurrence, the system token, all innerHTML sinks
        real = Path(shutil.copytree(app, work / "real" / app.name))
        panel = '<panel><table><search><query>index=main host="$name$" | stats count</query></search></table></panel>'
        write(real / "default" / "data" / "ui" / "views" / "acme_widget_form.xml",
              '<form version="1.1">\n<label>F</label>\n<fieldset><input type="text" token="name"><label>N</label></input></fieldset>\n'
              f"<row>\n{panel}\n</row>\n<row>\n{panel}\n</row>\n</form>\n")
        hits = [f for f in lint(real)["findings"] if f["rule"] == "SEC012"]
        check("the same token in two panels is reported at two different lines", len({f["line"] for f in hits}) == 2, str(hits)[:300])
        check("a quoted token gets the 'remove the quotes' fix", all("remove the quotes" in f["fix"] for f in hits), str(hits)[:300])
        write(real / "bin" / "acme_widget_sys.py", 'def client(request):\n    return request.get("system_authtoken") or request["session"]["authtoken"]\n')
        write(real / "appserver" / "static" / "acme_widget_view.js",
              "function draw(a, b) {\n  one.innerHTML = '<b>' + a + '</b>';\n  two.innerHTML = '<i>' + b + '</i>';\n}\n")
        report = lint(real)
        check("use of the system token is reported", any(f["rule"] == "SEC013" and "system_authtoken" in f["message"] for f in report["findings"]))
        sinks = [f["message"] for f in report["findings"] if f["rule"] == "SEC011" and "innerHTML" in f["message"]]
        check("every innerHTML sink is counted and the missing escaping is named",
              len(sinks) == 1 and "2 places" in sinks[0] and "nothing in this file escapes" in sinks[0], str(sinks)[:300])
        write(real / "bin" / "acme_widget_level.py", 'SETTING = "log_level"\n')
        append(real / "default" / "acme_widget_settings.conf", "\n[extra]\nnever_read_anywhere = 1\n")
        dead = [f["message"] for f in lint(real)["findings"] if f["rule"] == "CONF018"]
        check("a setting nothing reads is listed, one that is read is not",
              len(dead) == 1 and "never_read_anywhere" in dead[0] and "log_level" not in dead[0], str(dead)[:300])
        write(real / "default" / "data" / "ui" / "views" / "acme_widget_twice.xml",
              '<form version="1.1"><label>T</label><fieldset><input type="text" token="q"><label>Q</label></input></fieldset>'
              '<row><panel><table><search><query>index=main a=$q$ OR b=$q$ | stats count</query></search></table></panel></row></form>\n')
        twice = [f for f in lint(real)["findings"] if f["rule"] == "SEC012" and f["file"].endswith("twice.xml")]
        check("the same token twice on one line is one finding", len(twice) == 1, str(twice)[:300])

        # 12. second round of findings from a real audit
        more = Path(shutil.copytree(app, work / "more" / app.name))
        append(more / "default" / "restmap.conf", "\n[script:acme_widget_open]\nmatch = /acme_widget/open\nscript = acme_widget_open.py\n"
               "scripttype = persist\nhandler = acme_widget_open.Handler\npassSystemAuth = true\npython.version = python3\npython.required = 3.9\n")
        write(more / "bin" / "acme_widget_open.py",
              'import hashlib\nA = hashlib.sha256(b"x").hexdigest()\n\nB = hashlib.md5(b"x").hexdigest()\nURL = "https://127.0.0.1:8089/services"\n')
        write(more / "default" / "savedsearches.conf",
              "[Sync]\nsearch = | inputlookup acme_widget_state_lookup | outputlookup acme_widget_state_lookup\nenableSched = 1\ncron_schedule = 5 * * * *\n\n"
              "[Report]\nsearch = index=main earliest=-1h | stats count\nenableSched = 1\ncron_schedule = 9 * * * *\ndispatch.earliest_time = -1h\n"
              "dispatch.latest_time = now\ndisabled = 1\n")
        write(more / "default" / "data" / "ui" / "views" / "acme_widget_choice.xml",
              '<form version="1.1"><label>C</label><fieldset><input type="dropdown" token="sev"><label>S</label><choice value="high">High</choice>'
              '</input></fieldset><row><panel><table><search><query>index=main earliest=-1h severity=$sev$ | stats count</query></search>'
              "</table></panel></row></form>\n")
        report = lint(more)
        by_rule = {}
        for f in report["findings"]:
            by_rule.setdefault(f["rule"], []).append(f)
        check("no capability together with passSystemAuth is one error",
              [f["severity"] for f in by_rule.get("SEC013", []) if "acme_widget_open" in f["message"]] == ["error"], str(by_rule.get("SEC013"))[:300])
        check("the weak hash is reported at its own line, not at the first hashlib call",
              [f["line"] for f in by_rule.get("SEC018", [])] == [4], str(by_rule.get("SEC018"))[:200])
        check("hard-coded splunkd address", [f["line"] for f in by_rule.get("EXT083", [])] == [5], str(by_rule.get("EXT083"))[:200])
        live = [f for f in by_rule.get("EXT062", []) if "ship enabled" in f["message"]]
        check("scheduled searches that ship enabled: one finding, warning when one of them writes",
              len(live) == 1 and live[0]["severity"] == "warn" and "Sync" in live[0]["message"] and "Report" not in live[0]["message"], str(live)[:300])
        check("dropdown token without a filter is a lead",
              any(f["severity"] == "info" and "$sev$" in f["message"] for f in by_rule.get("SEC012", [])), str(by_rule.get("SEC012"))[:300])
        newer2 = Path(shutil.copytree(more, work / "more2" / app.name))
        write(newer2 / "default" / "savedsearches.conf", (newer2 / "default" / "savedsearches.conf").read_text().replace("disabled = 1\n", ""))
        write(more / "lookups" / "acme_widget_ref.csv", "a,b\n1,2\n")
        write(newer2 / "lookups" / "acme_widget_ref.csv", "a,b\n1,3\n")
        rel = [(f["severity"], f["message"][:40]) for f in lint(newer2, "--previous", str(more))["findings"] if f["rule"] == "REL003"]
        check("--previous: a search that ships enabled now, and a lookup whose content changed",
              sorted(s for s, _ in rel) == ["info", "warn"], str(rel))

        if VERBOSE:
            print("\nrule ids, audit fixture:", sorted(rules(audit)))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    failed = [name for name, passed, _ in RESULTS if not passed]
    print(f"\n{len(RESULTS) - len(failed)} of {len(RESULTS)} checks passed" + (f"; failed: {', '.join(failed)}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

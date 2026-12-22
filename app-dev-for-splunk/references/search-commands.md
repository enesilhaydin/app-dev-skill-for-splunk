# Custom search commands

Load this when adding an SPL command implemented in Python (`... | acmewidgetscore field=user`). It covers when a command is the right tool, registration, the four command types, the security duties Splunk puts on the author, where the command executes in a distributed search, and the failures that produce no useful message.

## Contents
1. Is a command the right tool
2. Files and registration
3. Command types and skeletons
4. Options and validation
5. Calling back into Splunk; where the command runs
6. Security responsibilities
7. Install, reload, debug
8. Silent failures and gotchas
9. Verify
10. Sources

## 1. Is a command the right tool

Prefer, in this order: plain SPL in a macro, `eval`/`lookup`/`rex`, a CSV or KV Store lookup, an external lookup, and only then a custom command. A command is code running with splunkd's permissions inside every search that uses it; it costs a process per search (per indexer too, for distributable streaming commands) and it is the app's largest attack surface after REST endpoints. Reach for it when the logic cannot be expressed in SPL or needs a library or an external call.

## 2. Files and registration

```
acme_widget/
├── bin/acmewidgetscore.py
├── bin/lib/                      # vendored splunklib
├── default/commands.conf
├── default/searchbnf.conf        # syntax help in the search bar
└── metadata/default.meta         # access and export
```

```ini
# default/commands.conf
[acmewidgetscore]
filename = acmewidgetscore.py
chunked = true
python.version = python3
python.required = 3.13
is_risky = false
```

```ini
# default/searchbnf.conf
[acmewidgetscore-command]
syntax = acmewidgetscore field=<field>
shortdesc = Adds <field>_length to each result.
description = Adds a field holding the length of the named field's value.
usage = public
example1 = ... | acmewidgetscore field=user
comment1 = Adds user_length to every result.
```

```ini
# metadata/default.meta
[commands/acmewidgetscore]
access = read : [ * ], write : [ admin, sc_admin ]
export = system

[searchbnf/acmewidgetscore-command]
export = system
```

- **MUST** Command names are letters and digits only. Splunk's guide limits a search command name to alphanumeric characters (a-z and 0-9). A stanza such as `[acme_score]` registers, passes `btool` and AppInspect, and can never be called: SPL cuts the name at the first other character and reports `Unknown search command 'acme'`. Use lowercase and an app prefix, because exported command names are global. [src: csc-create] [src: upstream-app-builder] [src: skill-tests]
- **MUST** `chunked = true`. `splunklib.searchcommands` implements only the chunked (version 2) protocol; without it the command dies with a transport-header parse error. For chunked commands the conf settings that apply are `filename`, `command.arg.<N>`, `is_risky`, `maxwait`, `maxchunksize`, `run_in_preview` and the Python keys. [src: upstream-app-builder] [src: commands-conf-spec]
- **MUST** `python.version = python3` and `python.required` on every stanza (`check_command_scripts_python_version`, `check_commands_conf_python_required`); the script exists in `bin/` (`check_command_scripts_exist_for_cloud`); no JavaScript commands (`check_js_use_in_custom_search_commands`). [src: ai-catalog]
- **INFO** By default a command is usable only inside its own app, by every role that can read the app: until the access controls are changed explicitly, the commands listed in `commands.conf` can be run by all roles. `export = system` makes it callable from any app; the value is case-sensitive and `SYSTEM` is silently ignored. [src: csc-access] [src: upstream-app-builder]

## 3. Command types and skeletons

| Type | Base class | Implement | Use for |
|---|---|---|---|
| Streaming | `StreamingCommand` | `stream(records)` | Transform each result independently |
| Generating | `GeneratingCommand` | `generate()` | Produce results; first command of a search |
| Reporting | `ReportingCommand` | `map(records)` and `reduce(records)` | Aggregate over the whole result set |
| Eventing | `EventingCommand` | `transform(records)` | Filter or reorder events, keeping them events |

```python
"""acmewidgetscore: adds <field>_length to every result."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))

from splunklib.searchcommands import Configuration, Option, StreamingCommand, dispatch, validators  # noqa: E402


@Configuration()
class AcmeWidgetScoreCommand(StreamingCommand):
    field = Option(require=True, validate=validators.Fieldname())

    def stream(self, records):
        for record in records:
            value = record.get(self.field, "")            # search results are untrusted input
            self.add_field(record, f"{self.field}_length", len(str(value)))
            yield record


dispatch(AcmeWidgetScoreCommand, sys.argv, sys.stdin, sys.stdout, __name__)
```

```python
@Configuration()
class AcmeWidgetListCommand(GeneratingCommand):
    limit = Option(require=False, default=100, validate=validators.Integer(1, 10000))

    def generate(self):
        for index, item in enumerate(fetch_items(limit=self.limit)):
            yield self.gen_record(_time=item["time"], _raw=json.dumps(item), id=item["id"])
```

- **SHOULD** Add fields with `self.add_field(record, name, value)` and build generated rows with `self.gen_record(...)`: fields added by plain assignment are not always carried to the output. [src: sdk-readme]
- **MUST** `requires_preop` and `streaming_preop` belong to the map phase of a `ReportingCommand` only. On a `StreamingCommand` the script dies at import with a generic "exited unexpectedly" message. [src: upstream-app-builder]
- **INFO** Complete examples of all four types: `splunk-app-examples/custom_search_commands/python`. [src: app-examples]

## 4. Options and validation

- **MUST** Declare every argument as an `Option` with a validator: `Integer(min, max)`, `Float`, `Boolean`, `Fieldname`, `Set("a", "b")`, `RegularExpression`, `Duration`, `List`, `Match(name, pattern)`. A missing required option then yields a clean error instead of a traceback, and values arrive typed and bounded.
- **MUST** Validate further in code whatever a validator cannot express (URL scheme and host, path components, lengths), and never pass an option or a field value to a shell, a file path, `eval`, or an unparameterised query. See section 6.

## 5. Calling back into Splunk; where the command runs

- **INFO** `self.service` is a `splunklib.client.Service` authenticated as the user running the search, available inside `stream`/`generate`/`map`/`reduce`/`transform`. Work done through it is subject to that user's permissions, which is what you want.
- **MUST** A streaming command is distributable: Splunk may run it on the indexers, where the search head's app settings and secrets do not exist. Configurations of apps deployed on the search head cannot be retrieved by a search command that runs on the indexer tier. If the command reads secrets or app configuration, pin it to the search head: [src: csc-deploy]

```python
@Configuration(distributed=False)
class AcmeWidgetEnrichCommand(StreamingCommand):
    ...
```

- **SHOULD** Place search-head-bound commands as late in the search as possible so they see fewer results; keep distributable commands free of network calls and heavy imports, since they start on every indexer for every search. [src: csc-deploy]
- **INFO** On Splunk Cloud no kind of output is supported at the indexer tier, custom search commands included: a command that sends data out must run on the search head. [src: cloud-service]
- **INFO** `required_fields` is part of the `getinfo` exchange that starts every invocation: it names the fields a command needs, and the list propagates back to the generating search, which then extracts only those ("selected fields mode"). In the SDK it is a configuration setting of streaming, eventing and reporting commands, for example `@Configuration(required_fields=["src", "dest"])`; the default is `None`, which selects all fields. Set it when the command reads a few known fields from wide events, to save extraction work. Once it is set, list every field the command reads: the SDK notes that a specified field that is missing raises no error, so a forgotten field shows up as empty values, not as a failure. [src: csc-qa] [src: sdk-source]

## 6. Security responsibilities

Splunk states it plainly: custom search commands run with splunkd's own permissions and outside any sandbox, so how secure a deployment is depends on how secure its custom search commands are. [src: csc-security]

- **MUST** Treat search results as untrusted input. Event fields are written by whoever can send data to Splunk. An unvalidated field in a shell command, file path, SQL or SPL string is an injection: Splunk's own example is unescaped semicolons reaching a shell. [src: csc-security]
- **MUST** Restrict who can run it. Besides `run_custom_command` (held by `user`, `power` and `admin` by default) limit the command itself when it does more than reshape data: [src: csc-access]

```ini
# metadata/default.meta
[commands/acmewidgetpurge]
access = read : [ acme_widget_admin, admin, sc_admin ], write : [ admin, sc_admin ]
```

- **MUST** Set `is_risky = true` on a command that writes or deletes data, sends data out, calls external systems or starts processes. The default is false, so an unmarked command runs from a crafted link or dashboard with no warning; marked, it gets the same confirmation as `delete` or `outputlookup`. [src: commands-conf-spec] [src: safeguards]
- **MUST** Stay off the file system. Persist through REST (KV Store or conf endpoints): a file written on one search head cluster member is not on the others, and file bugs can expose indexed data the user may not search. If you must spill to disk, create a directory with `tempfile.mkdtemp(dir=<dispatch dir>)`; the dispatch directory is in the search metadata (`dispatch_dir`) and Splunk deletes it with the job. Never use `/tmp` or `$TMPDIR`. [src: csc-security]
- **MUST** Never log or forward the session token the protocol hands the command.
- **SHOULD** Run searches and REST calls as the calling user (`self.service`), never with a stored higher-privileged credential on the user's behalf.

More on sinks and correct encodings: [security.md](security.md) section 4; how to test them: [security-testing.md](security-testing.md).

## 7. Install, reload, debug

- **INFO** A new command, or a changed script, needs a full `splunk restart`; `debug/refresh` does not register `commands.conf` stanzas. [src: upstream-app-builder]
- **INFO** Errors go to two places: ordinary Python exceptions to `$SPLUNK_HOME/var/log/splunk/python.log` and the job's messages; protocol-level failures to `search.log` in the job's dispatch directory (`$SPLUNK_HOME/var/run/splunk/dispatch/<sid>/search.log`, logger `ChunkedExternProcessorStderrLogger`). Check both. [src: upstream-app-builder]
- **INFO** There is no stand-alone self-test like `--scheme`: the protocol needs a real handshake. The quickest check is a search (section 9).

## 8. Silent failures and gotchas

| Symptom | Cause | Fix |
|---|---|---|
| `Unknown search command 'acme'` for `acme_score` | Name contains `_`, `-` or `.` | Letters and digits only |
| `External search command ... returned error code 1`, mentions the transport header | `chunked` missing or false | `chunked = true` |
| `exited unexpectedly with non-zero error code 1`, nothing else | Crash at import: missing vendored module, or `requires_preop` on the wrong class | Read `search.log` of the job; fix imports |
| Works in its own app, unknown elsewhere | Not exported, or `export = SYSTEM` | `export = system` in `[commands/<name>]` |
| Works on the search head, fails or returns nothing in distributed search | Streaming command ran on indexers without the app's configuration | `distributed=False`, or make the command self-contained |
| Added field missing from results | Field assigned directly on the record | `self.add_field(...)` |
| Runs on an unexpected Python | No `python.required`/`python.version` | Set both |
| `Could not find file` | `filename` wrong; it defaults to `<stanza>.py` | Set `filename` explicitly |

## 9. Verify

```spl
| makeresults count=3 | eval user="alice" | acmewidgetscore field=user
| makeresults | acmewidgetscore                         `comment("expect a clean 'field is required' error")`
| rest /services/data/commands splunk_server=local | search title=acmewidgetscore | table title eai:acl.app eai:acl.sharing
index=_internal source=*python.log acmewidgetscore
```

```bash
$SPLUNK_HOME/bin/splunk btool commands list acmewidgetscore --debug
```

Also run it as a user with only the `user` role, from another app (if exported), and against a distributed search if the app will see one. For a command marked risky, open a URL that carries the search and confirm the warning appears.

## 10. Sources

| Tag | Source |
|---|---|
| csc-create | https://dev.splunk.com/enterprise/docs/devtools/customsearchcommands/createcustomsearchcmd |
| csc-access | https://dev.splunk.com/enterprise/docs/devtools/customsearchcommands/manageaccesstocustom |
| csc-deploy | https://dev.splunk.com/enterprise/docs/devtools/customsearchcommands/packageanddeploycustom |
| csc-security | https://dev.splunk.com/enterprise/docs/devtools/customsearchcommands/securityresponsibilities |
| commands-conf-spec | https://help.splunk.com/en/splunk-enterprise/administer/admin-manual/10.4/configuration-file-reference/10.4.1-configuration-file-reference/commands.conf |
| safeguards | https://help.splunk.com/en/splunk-enterprise/administer/manage-users-and-security/9.4/best-practices-for-splunk-platform-security/spl-safeguards-for-risky-commands |
| cloud-service | Splunk Cloud Platform Service Details (help.splunk.com) |
| sdk-readme | https://github.com/splunk/splunk-sdk-python (README, `develop`) |
| sdk-source | `splunklib/searchcommands/streaming_command.py`, `eventing_command.py`, `reporting_command.py` in the `splunk-sdk` wheel (docstrings of `required_fields` and `clear_required_fields`) |
| csc-qa | https://www.splunk.com/en_us/blog/conf-splunklive/conf20-session-q-a-your-custom-search-command-questions-answered (Splunk blog, 2021) |
| app-examples | https://github.com/splunk/splunk-app-examples/tree/master/custom_search_commands/python |
| ai-catalog | https://dev.splunk.com/enterprise/reference/appinspect/appinspectcheck |
| upstream-app-builder | Splunk agent skills, `skills/splunk-app-builder/references/ext-search-commands.md` (Apache-2.0, commit 0b73ff9) |
| skill-tests | Test runs made while writing this skill (2026-12-21, AppInspect CLI 4.4.1): a command named `acme_score` and `export = SYSTEM` both passed AppInspect |

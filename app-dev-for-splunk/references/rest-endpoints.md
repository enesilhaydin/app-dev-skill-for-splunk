# Custom REST endpoints

Load this when an app adds its own route to splunkd, for a setup page, a UI, an integration or an MCP tool. It covers the three handler mechanisms, the settings that decide who can call the endpoint, exposure through Splunk Web, and the debugging traps. A custom endpoint is the surface most often found without an authorization check: read section 4 before writing one.

## Contents
1. Do you need one, and which kind
2. Persistent script handler
3. EAI handler for configuration objects
4. Authentication and authorization
5. Reaching it: ports, paths, `web.conf`
6. Input, output, errors
7. Install, reload, debug
8. Silent failures and gotchas
9. Verify
10. Sources

## 1. Do you need one, and which kind

Splunk already exposes conf files, credentials, KV Store collections, saved searches and search jobs over REST with access control built in. Add an endpoint only for logic those do not cover (validation against an external system, an operation combining several steps, a facade for a UI).

| Mechanism | `restmap.conf` | Class | Use for |
|---|---|---|---|
| Script interface, persistent | `[script:<name>]`, `scripttype = persist` | `splunk.persistconn.application.PersistentServerConnectionApplication` | Default choice: request/response logic, one long-lived worker |
| Script interface, per request | `[script:<name>]`, `scripttype = python` | `splunk.rest.BaseRestHandler` | Legacy style; a process per request |
| EAI (admin) | `[admin:<name>]` + `[admin_external:<name>]` | `splunk.admin.MConfigHandler` | CRUD over configuration objects with Splunk's standard list/edit/remove semantics |

Splunk's guidance is to use the script REST interface for app development in every use case but one: managing custom configuration files. Handlers must be Python; custom CherryPy controllers and Mako templates are being removed from what vetting accepts. [src: rest-dev] [src: cloudready] [src: ai-whatsnew]

These base classes live in Splunk's internal `splunk` package, not in `splunklib`: they exist only inside a Splunk installation and have no public API reference. [src: sdk-readme] [src: upstream-app-builder]

## 2. Persistent script handler

```ini
# default/restmap.conf
[script:acme_widget_rest_status]
match = /acme_widget/status
script = acme_widget_rest_status.py
scripttype = persist
handler = acme_widget_rest_status.Handler
python.version = python3
python.required = 3.13
requireAuthentication = true
capability = acme_widget_access
output_modes = json
passPayload = true
passSession = true
passSystemAuth = false
```

```python
"""REST endpoint /services/acme_widget/status."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))

from splunk.persistconn.application import PersistentServerConnectionApplication  # part of Splunk


class Handler(PersistentServerConnectionApplication):
    def __init__(self, command_line, command_arg):
        super().__init__()

    def handle(self, in_string):
        try:
            request = json.loads(in_string)
        except ValueError:
            return reply(400, {"error": "malformed request"})
        method = str(request.get("method", "")).upper()
        session = request.get("session") or {}
        user = session.get("user", "")               # the authenticated caller
        if method == "GET":
            return reply(200, {"app": "acme_widget", "status": "ok", "user": user})
        if method == "POST":
            try:
                body = json.loads(request.get("payload") or "{}")
            except ValueError:
                return reply(400, {"error": "body must be JSON"})
            name = str(body.get("name", ""))
            if not name.isidentifier() or len(name) > 64:
                return reply(400, {"error": "invalid name"})
            return reply(200, {"saved": name})
        return reply(405, {"error": "method not allowed"})


def reply(status, body):
    return {"status": status, "payload": json.dumps(body), "headers": {"Content-Type": "application/json"}}
```

- **MUST** With `scripttype = persist`, set both `script` and `handler`. Without `script` the endpoint answers 404 while `splunkd.log` fills with `No 'script' given for persistent REST handler`. [src: upstream-app-builder]
- **MUST** `handler` is `<module>.<Class>`; the module is the file in `bin/`. Every stanza needs its handler script in the package and both Python keys (`check_rest_handler_scripts_exist_for_cloud`, `check_script_restmap_conf_python_required`, `check_rest_handler_python_executable_exists`). [src: ai-catalog]
- **INFO** `handle(in_string)` receives one JSON document describing the request and returns a dict with `payload` and `status`. Both forms of `payload` are accepted: Splunk's own example returns a dict, which splunkd encodes as JSON; the example above returns a JSON string with an explicit `Content-Type`, which leaves nothing to guess. An existing handler that returns a dict does not need changing. The request document's keys are not specified in the public docs; the ones used above (`method`, `session.user`, `payload`) are what Splunk's examples and field use rely on. Read them with `.get()` and, while developing, log the key names (never the values) to see what your settings deliver. [src: rest-script] [src: app-examples]
- **INFO** Options for persistent handlers and their defaults: `passSession` true (user name and the caller's token), `passConf` true, `passPayload` false (`true` or `base64`), `passHttpHeaders` false, `passHttpCookies` false, `passSystemAuth` false, `output_modes` xml. Turn on only what the handler uses. [src: restmap-spec]
- **MUST NOT** Echo the request document back. With headers or cookies enabled it contains session material. [src: upstream-app-builder]

## 3. EAI handler for configuration objects

Use this when the endpoint manages named objects stored in a conf file and should behave like Splunk's own configuration endpoints.

```ini
# default/restmap.conf
[admin:acme_widget]
match = /acme_widget
members = acme_widget_accounts
capability.get = acme_widget_access
capability.post = acme_widget_admin
capability.delete = acme_widget_admin

[admin_external:acme_widget_accounts]
handlertype = python
handlerfile = acme_widget_accounts_handler.py
handlerpersistentmode = true
handleractions = list, edit, create, delete, _reload
python.version = python3
python.required = 3.13
```

- **MUST** Both stanzas are required: without `[admin:<name>]` listing the handler in `members`, it is never exposed. [src: upstream-app-builder]
- **MUST** Capability settings go on `[admin:<name>]`. Splunkd disregards capability checks placed under `[admin_external:<name>]`. [src: restmap-spec]
- **INFO** The handler subclasses `splunk.admin.MConfigHandler` and implements `setup()` plus `handleList`, `handleEdit`, `handleCreate`, `handleRemove`; it ends with `admin.init(Handler, admin.CONTEXT_APP_AND_USER)`. A working example ships in `splunk-app-examples/custom_endpoints/hello-world`. UCC generates these for add-on configuration pages. [src: app-examples] [src: ucc-rest]

## 4. Authentication and authorization

- **MUST** Leave `requireAuthentication` at its default `true`. [src: restmap-spec]
- **MUST** Put a capability on every endpoint. Custom REST endpoints are open to every role by default, so without one the lowest-privileged user can call it. `capability = <name>` applies to every method; `capability.<get|post|put|delete> = <name>` is per method; expressions with `and`, `or` and parentheses are allowed. [src: rest-access] [src: restmap-spec]

```ini
# default/authorize.conf
[capability::acme_widget_access]
[capability::acme_widget_admin]

[role_acme_widget_user]
acme_widget_access = enabled

[role_acme_widget_admin]
importRoles = acme_widget_user
acme_widget_admin = enabled
```

- **MUST** Define app-specific capabilities and roles; never change built-in roles or capabilities, never grant `admin_all_objects` (`check_authorize_conf_capability_not_modified`, `check_authorize_conf_admin_all_objects_privileges`). Document which built-in roles the administrator should give the capability to. [src: cloudready]
- **MUST** Act as the caller. Use the caller's session token for anything the handler does in Splunk (searches, conf reads, KV Store), so Splunk's own permission checks apply. Keep `passSystemAuth = false`: when it is on, every request reaches the handler with a system-level authentication token, and a handler that uses that token for whoever calls it is a privilege escalation. If system rights are unavoidable, check the caller's capability in code first and restrict what the privileged step can do. [src: restmap-spec]
- **MUST** Check ownership of every object addressed by id or name (the caller may only touch what they own or what their role allows). Several Splunk-built apps shipped endpoints where one user could read or change another's data. [src: svd-2025-0307] [src: svd-2026-0808]
- **INFO** Checking the caller in code: send `GET /services/authentication/current-context` (`output_mode=json`) with the caller's own session token and require the capability in the `capabilities` list of the answer; `roles` and `username` are there too. Do it before the privileged step, for every action, and answer 403 otherwise. This supplements `capability` in `restmap.conf`, which stays the first gate because splunkd enforces it before any code runs. [src: rest-ref]
- **MUST** Change state only on POST, PUT or DELETE, never on GET.
- **INFO** AppInspect does not look at `requireAuthentication`, `capability` or `passSystemAuth`: an endpoint open to everyone passes vetting. `scripts/lint_app.py` reports all three as SEC013. [src: skill-tests]
- **SHOULD** Bound abuse where it matters: `maxConcurrent`, `max_content_length`, and `acceptFrom` for endpoints only local code should reach. [src: restmap-spec]

## 5. Reaching it: ports, paths, `web.conf`

| From | URL | Needs |
|---|---|---|
| Management port (scripts, SDK, curl) | `https://<host>:8089/services/acme_widget/status` or `/servicesNS/<owner>/<app>/acme_widget/status` | Authentication |
| Browser code through Splunk Web | `/<locale>/splunkd/__raw/servicesNS/nobody/acme_widget/acme_widget/status` | An `[expose:...]` stanza |

```ini
# default/web.conf
[expose:acme_widget_rest_status]
pattern = acme_widget/status
methods = GET, POST
```

- **MUST** Expose every endpoint that browser code calls, and list every HTTP method it uses: a missing stanza gives 404 through Splunk Web although the endpoint works on 8089, a missing method gives 405. On Splunk Cloud the management port is closed by default, so `web.conf` exposure is the only way in. [src: rest-script] [src: upstream-app-builder]
- **MUST** An app's `web.conf` may contain only `[expose:*]` (keys `pattern`, `methods`) and `[endpoint:*]`, and only for its own endpoints (`check_web_conf`). `pattern` equals the `match` path without the leading slash; `*` matches one path element, `**` any number. Avoid wildcards wider than your own prefix. [src: cloudready] [src: web-conf-spec]
- **INFO** Without an ACL in `default.meta`, the owner and app segments of `/servicesNS/...` do not restrict a script endpoint: it answers under any namespace. Access control comes from the capability, not from the URL. [src: upstream-app-builder]
- **INFO** To let AI clients call the endpoint as an MCP tool, declare it in `tools.conf`: [ai-and-mcp.md](ai-and-mcp.md).

## 6. Input, output, errors

- **MUST** Treat method, query, form and body as untrusted: parse strictly, allow-list values, bound lengths, and reject what does not match. Never pass request data to a shell, a path, a deserialiser or an SPL string ([security.md](security.md) section 4). A URL supplied by the caller needs an allow-list before the handler fetches it (SSRF).
- **MUST** Return precise status codes (400 bad input, 403 not allowed, 404 unknown object, 405 wrong method) with a short JSON error. Put detail in the app log, not in the response.
- **MUST** Check the method for every action in the handler, and let nothing that changes state answer to GET: deleting, saving, toggling, starting a search, and also a "read" that calls a remote API or writes a cache. A GET needs no form and no anti-forgery token, so a link or an image tag in any page a logged-in user opens is enough to trigger it. A handler that dispatches on the last path segment and looks at the method for one action only leaves every other action open this way; `[expose:...]` with `**` and `GET` then publishes all of them. List methods per endpoint in `web.conf`, not once for the whole prefix. ([security-testing.md](security-testing.md) section 5 has the test.)
- **MUST** Log who did what (`user`, method, object, result), never tokens, headers, cookies or bodies.
- **SHOULD** Keep handlers quick and stateless; a persistent handler is one long-lived process shared by all requests, so module-level state is shared between users.
- **INFO** In a search head cluster a request lands on one member. Anything the endpoint stores must go through REST-backed storage (conf endpoints, KV Store, `storage/passwords`) so it replicates; a file written locally exists on that member only. The `restReplay*` settings are internal: do not set them. [src: restmap-spec] [src: csc-security]

## 7. Install, reload, debug

- **INFO** On an app Splunk already knows, new or changed `restmap.conf` stanzas load without a restart: `POST /services/apps/local/<app>/_reload` or `/services/configs/conf-restmap/_reload`. A brand-new app directory needs one restart. Python code changes in a persistent handler need the worker to restart (restart Splunk while developing). [src: upstream-app-builder]
- **INFO** `web.conf` is read by Splunk Web, not by the `restmap` reload. None of the sources read says that a new or changed `[expose:...]` stanza is picked up without a restart, so restart Splunk after adding one and confirm with a call through Splunk Web. [src: inference]
- **INFO** Crash output goes to different logs depending on the handler type, and the client sees little:

| Handler | Client sees | Traceback is in |
|---|---|---|
| `scripttype = persist` | 500 with `JSON reply had no "payload" value` | `splunkd.log`, tag `PersistentScript` |
| `scripttype = python` | 500 with the exception message | `python.log` |

[src: upstream-app-builder]

## 8. Silent failures and gotchas

A 404 has two independent causes that often occur together, and fixing one only uncovers the other. Separate them by calling the endpoint on the management port first: a 404 there is a `restmap.conf` problem (`script`, `match`, `members`, app not loaded); a 200 there with a 404 from the browser is a `web.conf` problem. Without access to the instance, check both in the files: `scripts/lint_app.py` reports them as EXT021 and EXT024.

| Symptom | Cause | Fix |
|---|---|---|
| 404 on a persistent endpoint that looks configured | `script =` missing | Set `script` and `handler` |
| Works with curl on 8089, 404 from the dashboard | No `[expose:...]` stanza covering the path | Add it, restart, call again through Splunk Web |
| GET works through Splunk Web, POST returns 405 | Method not listed in `methods` | List every method |
| Low-privileged user can call an admin function | No `capability` on the stanza | Add one; test as that user |
| Everyone gets 403 after a capability was added | No role holds the new capability yet; do not assume that administrators receive it automatically | Assign the app's role, or have the administrator add the capability to a role; test as each role |
| Capability set but not enforced on an EAI endpoint | Set under `[admin_external:...]` | Move it to `[admin:...]` |
| 500 `JSON reply had no "payload" value` | Handler raised | Read `splunkd.log` |
| `ModuleNotFoundError` in the worker | Dependency not vendored or `sys.path` not set before the import | [python-runtime.md](python-runtime.md) section 4 |
| Change to `restmap.conf` ignored on a new app | `_reload` works only for apps Splunk has already loaded | Restart once |
| Data saved by the endpoint missing on other cluster members | Handler wrote a local file | Store through REST or KV Store |

## 9. Verify

```bash
# admin, then a user holding only the 'user' role, then no credentials
curl -sk --netrc-file ~/.netrc.splunk-dev "https://localhost:8089/services/acme_widget/status?output_mode=json"
curl -sk -u lowpriv "https://localhost:8089/services/acme_widget/status"          # expect 403 without the capability
curl -sk "https://localhost:8089/services/acme_widget/status"                     # expect 401
curl -sk --netrc-file ~/.netrc.splunk-dev -X POST -d '{"name":"../../x"}' "https://localhost:8089/services/acme_widget/status"   # expect 400
$SPLUNK_HOME/bin/splunk btool restmap list script:acme_widget_rest_status --debug
```

```spl
index=_internal source=*splunkd.log PersistentScript acme_widget
index=_internal source=*splunkd_access.log acme_widget/status | table _time user method uri status
```

The authorization tests (other role, other user's object, no session, cross-site request) are spelled out in [security-testing.md](security-testing.md).

## 10. Sources

| Tag | Source |
|---|---|
| rest-dev | https://dev.splunk.com/enterprise/docs/devtools/customrestendpoints |
| rest-script | https://dev.splunk.com/enterprise/docs/devtools/customrestendpoints/customrestscript |
| rest-access | https://dev.splunk.com/enterprise/docs/devtools/customrestendpoints/customrestmanageaccess |
| rest-ref | https://help.splunk.com/en/splunk-cloud-platform/rest-api-reference/10.2.2510/access-endpoints/access-endpoint-descriptions (`authentication/current-context` and its response keys) |
| restmap-spec, web-conf-spec | https://help.splunk.com/en/splunk-enterprise/administer/admin-manual/10.4/configuration-file-reference/10.4.1-configuration-file-reference/ (`restmap.conf`, `web.conf`) |
| cloudready | https://dev.splunk.com/enterprise/docs/planapps/cloudready |
| csc-security | https://dev.splunk.com/enterprise/docs/devtools/customsearchcommands/securityresponsibilities |
| ai-catalog | https://dev.splunk.com/enterprise/reference/appinspect/appinspectcheck |
| ai-whatsnew | https://dev.splunk.com/enterprise/docs/relnotes/relnotes-appinspectcli/whatsnew |
| app-examples | https://github.com/splunk/splunk-app-examples/tree/master/custom_endpoints/hello-world |
| ucc-rest | https://splunk.github.io/addonfactory-ucc-generator/advanced/custom_rest_handler/ |
| sdk-readme | https://github.com/splunk/splunk-sdk-python (README) |
| svd-2025-0307, svd-2026-0808 | https://advisory.splunk.com/advisories/SVD-2025-0307 , https://advisory.splunk.com/advisories/SVD-2026-0808 |
| upstream-app-builder | Splunk agent skills, `skills/splunk-app-builder/references/ext-rest-endpoints.md` (Apache-2.0, commit 0b73ff9) |
| skill-tests | Test runs made while writing this skill (2026-12-21, AppInspect CLI 4.4.1): an endpoint with `requireAuthentication = false`, no capability and `passSystemAuth = true` produced no AppInspect finding |

# Security: secure development rules for Splunk apps

Purpose: rules, reasons and correct patterns for authors building Splunk apps. Load this before writing any code that touches secrets, REST endpoints, search commands, dashboards, outbound calls, files or processes. For how to test and review an app, see `security-testing.md`.

Contents: 1 Threat model | 2 Secrets | 3 Authentication and authorization of app surfaces | 4 Untrusted input and injection sinks | 5 Dashboards and JavaScript | 6 SPL safeguards | 7 Outbound network | 8 File system, process, logging | 9 Supply chain | 10 LLM features | 11 Sources

Level key: **MUST** = fails AppInspect/Cloud vetting or is directly exploitable; **SHOULD** = documented or well-founded best practice; **INFO** = fact. "Inference" marks reasoning that no fetched page states. Sibling files: `rules.md`, `rest-endpoints.md`, `search-commands.md`, `inputs.md`, `alert-actions.md`, `kvstore.md`, `setup-pages.md`, `dashboards-and-ui.md`, `knowledge-objects.md`, `cloud-requirements.md`, `python-runtime.md`, `ai-and-mcp.md`, `packaging-and-release.md`.

---

## 1. Threat model

Attackers to design against:

| Actor | What they control | Typical abuse |
|---|---|---|
| Low-privileged Splunk user (role `user`, sometimes `power`) | Requests to your REST endpoints, search commands, dashboard inputs, saved objects they own | Call endpoints that lack a capability check; read other users' objects (IDOR); use your privileged code path to run searches or read secrets as a higher role |
| Author of a crafted link or dashboard | A URL (`q`, `sid`, tokens, drilldown values) a victim opens while logged in | SPL injection through tokens, XSS, CSRF, hidden risky commands |
| Whoever controls ingested data | Event fields, hostnames, file names, JSON keys, alert payload values | Injection through search results into shell, SPL, paths, HTML, XML, deserialisers |
| Compromised upstream API or user-supplied URL | HTTP responses and redirect targets | SSRF, oversized or malformed responses, TLS downgrade, tampered data fed to parsers |
| Malicious or compromised app, dependency or binary | Code inside the Splunk process tree | Everything below; `export = system` objects; vendored libraries; self-updating code |

What the app runs as:
- **INFO** Custom search commands have the permissions of splunkd and are not sandboxed, so a deployment is only as secure as the custom search commands installed on it. [src: csc-security]
- **INFO** Scripted inputs, modular inputs, alert actions and REST handlers also run as the Splunk service user (inference from the same process model; the page above names search commands only). Admin access plus an app upload equals code execution as that user. [src: pentest-notes, svd-2026-0403]
- **INFO** On Splunk Cloud, extension points run in a restricted namespace: read-only `$SPLUNK_HOME` with named exceptions (see section 8). [src: cloudready]

What must hold:
1. A user can only do through your app what their role could already do without it. Never use a service credential to act on behalf of a lower-privileged caller.
2. Secrets are readable only by principals that hold `list_storage_passwords` (or `admin_all_objects`) and never appear in files, logs, URLs, dashboards or KV Store.
3. Data from outside the trust boundary is validated and encoded for the sink it reaches.
4. The app makes only encrypted, certificate-verified outbound connections to destinations it intends to reach.
5. The app writes only inside its own directory, its log files and the search's dispatch directory.

Reality check: even Splunk-built apps shipped missing-authorization, SPL-injection, log-leak and deserialisation bugs in 2024-2026. [src: svd-2026-0808, svd-2026-1106, svd-2024-1205]

---

## 2. Secrets

### 2.1 Storage
- **MUST** Store every API key, password, token and private key through the `storage/passwords` REST endpoint (Python SDK `service.storage_passwords`). Cloud vetting rejects plaintext secrets, other encryption schemes and KV Store storage. [src: secret-dev, cloudready, cloudvetting]
- **MUST** Never ship `passwords.conf` or `local/passwords.conf` in the package (`check_passwords_conf_deny_list`, `check_that_local_passwords_conf_does_not_exist`): values are plaintext or encrypted with a host-specific `splunk.secret` and are not transferable between instances. Create credentials at runtime from a setup page (see `setup-pages.md`). [src: appinspect]
- **MUST** Never ship a HEC token in `inputs.conf` (`check_inputs_conf_for_http_inputs`), `user-seed.conf` (`check_user_seed_conf_deny_list`), or sensitive hostnames and IPs (`check_hostnames_and_ips`). [src: appinspect]
- **MUST** Do not store secrets in `collections.conf`/KV Store. Real case: On-Call (VictorOps) app, cleartext in the app KV Store. [src: secret-dev, svd-2026-0808]
- **SHOULD** Never hard-code or generate predictable default credentials (AI Toolkit container connections, CWE-798). [src: svd-2026-0808]
- **INFO** The file format is `[credential:<realm>:<username>:]` with `password = <encrypted>` in `$SPLUNK_HOME/etc/apps/<app>/local/passwords.conf`. Only the password is encrypted, with a key on the same server; usernames and realms are readable. [src: secret-dev, passwords-conf, rest-ref]

### 2.2 Realm and name conventions
- **INFO** POST parameters: `name` (username, required), `password` (required), `realm` (optional). Multiple secrets per user need distinct realms. The `{name}` path segment is `realm:username:` (colons bound the name; URL-encoded `%3A` in links). [src: secret-dev, rest-ref]
- **SHOULD** Use one realm per app and credential kind, for example `acme_widget` or `acme_widget_proxy`, and a stable username that is the account's logical name. Inference: forbid `:` in account names you use as `name`, since colons delimit `realm:user:`.
- **SHOULD** Fetch by exact realm and username, never "first credential in the list": listing returns every secret the caller may read.

### 2.3 Scoping and who can read
```
# store in app context (owner nobody = app-level, shared)
POST https://localhost:8089/servicesNS/nobody/acme_widget/storage/passwords
     name=svc_account&password=<secret>&realm=acme_widget
```
[src: secret-dev]
- **INFO** Endpoint authorization: GET needs `list_storage_passwords`; POST/DELETE need `edit_storage_passwords`. Default roles per the 10.2 capability table: `list_storage_passwords` admin only; `edit_storage_passwords` power and admin. [src: rest-ref, caps-table]
- **INFO** `admin_all_objects` takes its holder past every ACL restriction; the capability table compares it with root on a Unix system. [src: caps-table]
- **INFO** GET returns `clear_password`, `encr_password`, `password` (always `********`), `realm`, `username`. So any holder of `list_storage_passwords` reads cleartext, including through SPL `| rest /services/storage/passwords` (inference: the limits.conf setting `view_cleartext_spl_rest` defaults to true, which confirms the SPL path). [src: rest-ref, limits-conf]
- **Implication:** secrets defend against file-system readers and low-privilege users, not against Splunk admins. Treat an admin as able to read every secret; give third-party API credentials the least upstream privilege possible, and document rotation.
- **SHOULD** Narrow object ACLs in `metadata/default.meta` only as defence in depth. Role capabilities still apply; ACLs do not override them. [src: secret-dev-rbac]
```
[passwords/credential%3Aacme_widget%3Asvc_account%3A]
access = read : [admin], write : [admin]
export = none
```
- **MUST NOT** ship `[passwords] access = read : [*]` (all users read every `passwords` object) or `export = system` on a secret unless a companion app genuinely needs it; export lets any app context use it. [src: secret-dev-rbac]
- **MUST** `check_limits_conf_only_contains_storage_passwords_masking`: an app's `limits.conf` may only hold password-masking settings. Leave masking to the admin: `[storage_passwords_masking]` has `view_cleartext_allowlist` (default `*`), `view_cleartext_spl_rest` (default true), `mask_encr_password` (default false). [src: appinspect, limits-conf]
- **SHOULD** Request the minimum role: your code path that reads a secret should run under a session whose user holds `list_storage_passwords`, or a dedicated app capability checked by your endpoint (section 3). Do not use `passSystemAuth` just to read secrets for arbitrary callers.

### 2.4 Search head clusters
- **INFO** The captain replicates `splunk.secret` to members at cluster creation, and credentials that apps store for their own use are replicated by the cluster automatically as well. Write secrets via REST on any member, never by editing `passwords.conf`. [src: secret-deploy, csc-security]
- **INFO** Clear-text `pass4SymmKey`/`sslPassword` values in an app's `default/` stay readable there even after Splunk obfuscates the `local/` copy; do not ship them. [src: secret-deploy]

### 2.5 Where secrets must never appear
- **MUST** Logs: Cloud forbids logging secrets or sensitive data. Add-on Builder < 4.1.4 logged proxy credentials, global-account credentials, password fields and session tokens; the Palo Alto add-on < 2.0.2 logged a client secret to `_internal`; Secure Gateway logged session and authorization tokens; MCP Server < 1.0.3 logged tokens to `_internal`. [src: cloudready, svd-2024-0111, svd-2024-0110, svd-2025-1105, svd-2025-0302, svd-2026-0407]
- **MUST** URLs: no secrets in query strings (`check_for_sensitive_info_in_url`); they reach proxy logs, `splunkd_access.log` and browser history. Send tokens in headers or POST bodies. [src: appinspect]
- **MUST** Dashboards, saved searches, macros, lookups, `default/*.conf`: no secrets. Tokens must not echo secret values into panels.
- **MUST** Conf files other than via `storage/passwords`: a "password" field in a custom conf is plaintext.
- **SHOULD** On update, never return the stored secret to the browser. Return a boolean "is set" and accept a new value only.
- **SHOULD** After an advisory-class leak, remediation requires deleting the logs, deleting indexed events and rotating credentials. Design so rotation is one step. [src: svd-2024-0111]

Correct pattern (Python, runs inside a splunkd-launched script with a session key):
```python
import splunklib.client as client

def get_secret(session_key, app, realm, username):
    svc = client.connect(token=session_key, owner="nobody", app=app)
    for p in svc.storage_passwords:
        if p.content.realm == realm and p.content.username == username:
            return p.content.clear_password   # never log this value
    raise LookupError("credential not found")  # message must not echo the secret
```
(`clear_password`, `realm`, `username` are the documented response keys [src: rest-ref]; the loop idiom is inference.)

---

## 3. Authentication and authorization of app-defined surfaces

### 3.1 REST endpoints (`restmap.conf`, `web.conf`)
Detail and handler patterns are in `rest-endpoints.md`; the security rules:
- **MUST** Leave `requireAuthentication` at its default `true`; never set it to `false`. [src: restmap]
- **MUST** Put a capability on every endpoint stanza: `capability = <name>` (any method) or `capability.<get|post|put|delete> = <name>`; boolean expressions with `or`, `and`, `()` are allowed. Reason: unless a capability says otherwise, every role can reach a custom REST endpoint [src: rest-access]. Missing authorization is the most common app-level advisory class (Secure Gateway, AI Toolkit, Stream, Observability app). [src: restmap, svd-2026-0801, svd-2026-0808, svd-2026-1110]
- **MUST** Put capabilities on `[admin:<name>]` stanzas. `[admin_external:<name>]` is the Python EAI handler registration, and splunkd disregards capability checks placed there. [src: restmap]
```
# default/restmap.conf
[admin:acme_widget]
match = /acme_widget
members = acme_widget_settings

[admin_external:acme_widget_settings]
handlertype = python
handlerfile = acme_widget_settings.py
handlerpersistentmode = true
handleractions = list, edit
python.version = python3
python.required = 3.13

# persistent script endpoint
[script:acme_widget_rest_status]
match = /acme_widget/status
script = acme_widget_rest_status.py
scripttype = persist
handler = acme_widget_rest_status.Handler
requireAuthentication = true
capability.get = acme_widget_access
capability.post = acme_widget_admin
passSystemAuth = false
python.version = python3
python.required = 3.13
```
(The `[admin:...]` stanza above needs its own `capability` lines, because the ones under `[admin_external:...]` are ignored. Set both Python keys: `python.required` for Splunk 10.2 and later, `python.version` for older versions and for AppInspect. Full examples: `rest-endpoints.md`.) [src: restmap]
- **MUST** Define app capabilities in `authorize.conf` rather than re-using `admin_all_objects`. Cloud vetting rejects modified built-in capabilities (`check_authorize_conf_capability_not_modified`), `[commands:user_configurable]` (can disable `nsjail`), O11y roles/capabilities, and roles that can delete from internal indexes (`check_delete_indexes_allowed`). [src: appinspect]
```
# default/authorize.conf
[capability::acme_widget_admin]

[role_acme_widget_admin]
importRoles = user
acme_widget_admin = enabled
```
(role/capability stanza shape per `authorize.conf` convention; `check_authorize_conf_role_names` constrains role names.) [src: appinspect]
- **SHOULD** `passSystemAuth` (default `false`) hands the handler a system-level authentication token with every request. With it on, your handler can act with system rights regardless of caller, so every action needs an explicit capability check in code first. Default to the caller's session key. [src: restmap]
- **SHOULD** Check object ownership in the handler (IDOR): derive the user from the session, filter by owner, reject ids the caller does not own. AI Toolkit experiment history and Secure Gateway KV data were exposed this way. [src: svd-2026-0808, svd-2025-0307]
- **SHOULD** Set `acceptFrom` to loopback or known networks for internal-only endpoints, `maxConcurrent` to bound load, and keep state changes on POST/DELETE, never GET. [src: restmap]
- **MUST** Expose endpoints to the browser only with `web.conf` `[expose:<unique_name>]`, listing only the methods the UI needs: `methods` defaults to `GET`; patterns support `*` (one path element) and `**` (any number), so avoid `**`. Leave `skipCSRFProtection` unset (the spec reserves it for the login endpoint). `check_web_conf` allows only `[endpoint:*]` and `[expose:*]` (with just `pattern=` and `methods=`) and `check_cherrypy_controllers` forbids custom CherryPy controllers in Cloud. [src: web-conf, appinspect]
```
# default/web.conf
[expose:acme_widget_settings]
pattern = acme_widget/settings
methods = GET,POST
```
- **MUST** Run searches and read data as the caller (`splunklib` with the caller's token), not as `nobody`/system. Bugs of this class: a low-privileged user able to run a search as `nobody` (DeploymentServerConfig app), ES search-macro permission escalation. [src: svd-2024-1002, svd-2026-1106]

### 3.2 Custom search commands
Details in `search-commands.md`.
- **MUST** Treat the command as running with splunkd's rights; do not expose file, shell or network primitives. [src: csc-security]
- **SHOULD** Restrict by role: out of the box, any logged-in user can run a custom search command. The `run_custom_command` capability gates all custom commands and is held by user, power and admin by default; you can narrow with role-scoped `commands.conf`/`default.meta` access. [src: csc-security, caps-table]
- **SHOULD** Avoid `passauth = true` (and chunked commands always receive a token): the header carries `authToken`/`sessionKey`; never log the header or pass it onward. [src: commands-conf]
- **MUST** Mark commands that write, delete, export, send or execute with `is_risky = true` (section 6). [src: commands-conf]

### 3.3 Scripted inputs, modular inputs, alert actions
- **SHOULD** Avoid `passAuth = <user>` in `inputs.conf`: Splunk then creates a token for the named user and writes it to the script's stdin, so a compromised script gets that user's rights. If you must, use a dedicated least-privilege user, read the token once, and never log it. (Inference on consequence; mechanism is sourced.) [src: inputs-conf]
- **MUST** Alert action payloads (`payload_format` json/xml) contain search results and the session key: validate every field as untrusted and never log the payload (see `alert-actions.md`). [src: appinspect]
- **MUST** No scripts that need privilege elevation: no `sudo`, `su`, `groupadd`, `useradd`; no reverse shells; no root escalation. [src: cloudvetting, cloudready]

### 3.4 `default.meta` ACLs and export
- **MUST** (Cloud) Global app `[]` write access must include `sc_admin`; set `export = none` in `[]` and export individual object types granularly (`[commands]`, `[alert_actions]`, `[lookups]` and so on). For HTML dashboards the page strongly recommends `none`. [src: cloudready]
- **SHOULD** Default objects to app-private read for roles that need them; never `access = read : [*], write : [*]`. Review every `export = system`. [src: cloudready, secret-dev-rbac]
```
[]
access = read : [ * ], write : [ admin, sc_admin ]
export = none

[commands/acmewidgetsync]
export = system
```
(Command names are alphanumeric only: a name with an underscore or hyphen can be configured and then never invoked. See `search-commands.md`.)
- **SHOULD** Collections get their own stanza `[collections/<name>]`; see `kvstore.md`. KV data owned by `nobody` has no per-user owner, which let a low-privileged user edit other users' rows in the Secure Gateway collections. Enforce owner fields in code. [src: svd-2025-0307]

---

## 4. Untrusted input and injection sinks

- **MUST** Treat as untrusted: search results and event fields, dashboard tokens and form inputs, REST payloads and URL parameters, modular input parameters, alert action payloads, files an upload endpoint accepts, and every upstream API response. A search result can contain any string at all. [src: csc-security]
- **MUST** Validate first (allow-list or strict regex, length, type), then encode for the exact sink. Do not write string denylists for SPL or shell: safeguard bypasses came through `map`, `pivot`, `collect` aliases, `tstats` JSON, `rex` field names and subsearches. [src: svd-2023-0209, svd-2023-0204, svd-2023-0210, svd-2022-1105, svd-2022-1103, svd-2025-1210]

| Sink | Rule | Correct pattern | Evidence |
|---|---|---|---|
| SPL built in code or macros | **MUST** validate identifiers (index, field, sourcetype) against allow-lists; quote values; never concatenate free text into the command position; run as the caller | `if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", idx): raise`; value: `'"' + v.replace("\\","\\\\").replace('"','\\"') + '"'` (inference) | SVD-2026-1106, SVD-2026-1007 |
| Shell / OS command | **MUST** no `shell=True`, `os.system`, `os.popen`; argument list; validate arguments; reject leading `-` or use `--` | `subprocess.run([bin, "--flag", arg], shell=False, timeout=30, check=True)` | csc-security warns that a semicolon left unescaped can let an attacker run a program of their choice; SVD-2026-0614 (btool helper), SVD-2024-0705 |
| File path | **MUST** resolve and contain: reject `..`, absolute paths, symlinks, drive letters | see snippet below | csc-security, SVD-2023-0608, SVD-2026-0703 |
| HTML / JS output | **MUST** encode in the output context; no `innerHTML`/`.html()` with data; allow-list URL schemes (`https:`, relative) | `el.textContent = v`; `$("<a>").attr("href", safeUrl(v)).text(v)` | SVD-2023-0610, SVD-2026-1106 |
| XML / XSLT | **MUST** do not accept XSLT; parse third-party XML with entity resolution and network access disabled | `lxml.etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)` (inference on library choice) | SVD-2023-1104 (XSLT upload RCE), SVD-2026-1110 (XXE) |
| Deserialisation | **MUST** never unmarshal untrusted data: no `pickle`, `jsonpickle`, `marshal`, `yaml.load` (use `yaml.safe_load`), model files with embedded pickle | `json.loads` plus schema checks | cloudready, SVD-2024-1205, SVD-2026-0808 |
| Outbound URL (SSRF) | **MUST** allow-list scheme (`https`) and host; resolve and reject loopback, link-local (169.254.0.0/16), private ranges; do not follow redirects blindly | see snippet below | SVD-2026-0801, SVD-2026-0808 (Talos), cloudready |
| Log lines | **SHOULD** strip CR/LF from user data (log injection) | `v.replace("\r"," ").replace("\n"," ")` (inference) | SVD-2023-0810, SVD-2026-1001 |
| Templates | **MUST** no custom Mako templates (`appserver/templates/`, `appserver/modules/`) | use Simple XML, JS views or UCC | appinspect |

Path containment and URL gate (inference patterns; advisories motivate them):
```python
import os, ipaddress, socket
from urllib.parse import urlsplit

def inside(base, user_path):
    base = os.path.realpath(base)
    p = os.path.realpath(os.path.join(base, user_path))
    if os.path.commonpath([base, p]) != base:
        raise ValueError("path escapes base")
    return p

ALLOWED_HOSTS = {"api.example.com"}          # from config, admin-editable only
def check_url(u):
    s = urlsplit(u)
    if s.scheme != "https" or s.hostname not in ALLOWED_HOSTS or s.port not in (None, 443):
        raise ValueError("url not allowed")
    for ai in socket.getaddrinfo(s.hostname, 443):
        ip = ipaddress.ip_address(ai[4][0])
        if ip.is_loopback or ip.is_link_local or ip.is_private:
            raise ValueError("internal address")
```
- **SHOULD** Resolve once and connect to the checked IP, or re-check after redirects, to avoid DNS rebinding (inference).
- **MUST** `check_symlink_outside_app`, `check_manipulation_outside_of_app_container`: no symlink leaving the app and no conf pointing outside it. [src: appinspect]
- **MUST** Archive uploads: reject `..`, absolute names and links in tar/zip members before extraction (`extractall` on untrusted archives is the pattern behind the app-install traversal bug). [src: svd-2026-0703, svd-2026-0403]
- **SHOULD** Return generic errors to the caller; put detail in the app log without secrets.

---

## 5. Dashboards and JavaScript

See `dashboards-and-ui.md` for build rules. Security rules:

### 5.1 Tokens
| Filter | Meaning | Default on |
|---|---|---|
| `$tok\|s$` | wraps in quotes and escapes embedded `"` | nothing; you add it |
| `$tok\|h$` | HTML-valid | `<html>` element |
| `$tok\|u$` | URL-valid | `<link>` element |
| `$tok\|n$` | disables the default filter, no escaping | n/a |
[src: tokens]
- **MUST** Put `|s` on every token inside a search value: `index=main app=$app_name|s$`. [src: tokens]
- **MUST NOT** use `|n` on user-controlled tokens; `|n` in an `<html>` panel removes `|h`, an XSS sink. Set `<html tokens="false">` where token replacement is not needed. [src: tokens, simplexml-ref]
- **MUST NOT** place free-text tokens in command or field-name position; `|s` only quotes values (inference). Use `<choice>`, a `<condition match="...">` regex check, or `<eval token="...">` to validate. SVD-2022-0604 let a form token carry risky commands in a cross-origin request. [src: tokens, svd-2022-0604]
- **SHOULD** Keep `|u` on tokens in `<link>`; do not build links from tokens that can begin with `//` or `javascript:` (inference).

### 5.2 HTML panels and web.conf knobs
- **INFO** These are admin settings, not app settings (`check_web_conf` allows only `[endpoint:*]`/`[expose:*]` in an app's `web.conf`). Know them to explain behaviour. [src: web-conf, appinspect]
```
dashboard_html_allow_inline_styles = <boolean>        # default true
dashboard_html_allow_embeddable_content = <boolean>   # default false; strips <embed>/<iframe>
dashboard_html_wrap_embed = <boolean>                 # default true; wraps <embed> in <iframe sandbox>
dashboard_html_allow_iframes = <boolean>              # default true
dashboard_html_allowed_domains = <comma-separated list>  # default empty; other iframe src gets sandbox
```
[src: web-conf]
- **MUST** (Cloud) Splunk Web apps must not contain iframes, must not import Splunk Web files directly (`check_hotlinking_splunk_web_libraries`) and must not send telemetry. [src: cloudready, appinspect]
- **SHOULD** Never ask users to enable `dashboard_html_allow_embeddable_content`; the spec itself names it as a possible security risk. [src: web-conf]
- **INFO** `pdfgen_trusted_hosts` limits which image hosts PDF export fetches. [src: web-conf]

### 5.3 External content and redirects
- **INFO** `web-features.conf` stanza `[feature:dashboards_csp]`: `enable_dashboards_external_content_restriction` (default true; Studio gets a `Content-Security-Policy` header that blocks external images outside the list; Classic shows a warning modal), `enable_dashboards_redirection_restriction` (default true; modal on external redirects), `dashboards_trusted_domain.<name>` (6500 characters max, leftmost `*` only). The documentation tells administrators to leave these feature settings on. [src: web-features, dtdl]
```
[feature:dashboards_csp]
dashboards_trusted_domain.acme_cdn = assets.example.com
```
- **MUST** Ship images, CSS and JS inside the app (`appserver/static/`, referenced as `/static/app/acme_widget/...`). No remote scripts, fonts or images. [src: simplexml-ref, cloudready]
- **SHOULD** Do not require admins to widen the list or disable enforcement. Custom URL drilldowns to external hosts always raise the redirect modal unless trusted. [src: dtdl-blog]
- **MUST** `check_workflow_actions_link_uri_does_not_use_http_protocol`: external workflow links use https. [src: appinspect]

### 5.4 Custom JavaScript
- **MUST** Simple XML dashboards need `version="1.1"` on the root `<dashboard>`/`<form>` (jQuery 3.5+; Cloud accepts only 1.1). `check_simplexml_standards_version`, `check_html_dashboards` (HTML dashboards deprecated). [src: jquery, jquery-dev, appinspect]
```xml
<dashboard version="1.1" script="acme_widget.js" stylesheet="acme_widget.css">
```
Files live under `appserver/static/` (`script="myApp:myScript.js"` for another app). [src: simplexml-ref]
- **MUST** Custom JS has no documented sandbox or CSP: it runs with the user's session. Avoid `innerHTML`, `.html(data)`, `document.write`, `eval`, `new Function`, string `setTimeout`; use `textContent`/`.text()`. [src: simplexml-ref (absence of any restriction), inference]
- **MUST** `check_for_vulnerable_javascript_library_usage`, `check_javascript_sdk_version`: vendor current libraries, no CDN links. [src: appinspect]
- **MUST** No telemetry in JS (`check_for_telemetry_metrics_in_javascript`, `check_telemetry_endpoint_usage_in_javascript`). Studio legacy custom visualizations warn (`check_for_legacy_custom_visualizations`). [src: appinspect]
- **MUST** `check_static_directory_file_allow_list`: `static/` holds only known file types. [src: appinspect]
- **SHOULD** Encode XSS-prone fields consistently: past XSS bugs came from panel titles, notes, tooltips and format options, data-model names, anchor `href` in nav, Base64 images and the `module` tag in views. [src: svd-2026-1106, svd-2026-0801, svd-2022-1109, svd-2025-1204, svd-2023-0202, svd-2023-0203]
- **INFO** Splunk recommends reviewing the OWASP Top Ten, scanning apps that have a user interface with a dynamic scanner such as OWASP ZAP, and testing manually against the OWASP testing guide. How to do that for an app: `security-testing.md`. [src: secure-dev]

---

## 6. SPL safeguards for risky commands

- **INFO** Risky list (Enterprise 9.4 page): `collect`, `delete`, `dump`, `map`, `mcollect`, `meventcollect`, `outputcsv`, `outputlookup`, `run`, `runshellscript`, `script`, `sendalert`, `sendemail`, `tscollect`. Search app: warning when a link loads a search with these (a search typed by hand gets no warning). Dashboards: inputs and visualizations with risky searches wait instead of running on load; the user clicks the error icon. [src: safeguards]
- **INFO** Attack the safeguard stops: a crafted link or edited dashboard that exfiltrates, deletes or overwrites data. [src: safeguards]
- **MUST** In `commands.conf` mark your commands: `is_risky = true` for anything that writes data, deletes, exports, sends messages, calls external services or executes processes. Default is `false`, so omission silences the warning. (Setting `is_risky` valid for chunked commands.) [src: commands-conf; recommendation is inference]
```
[acmewidgetexport]
filename = acmewidgetexport.py
chunked = true
is_risky = true
python.version = python3
python.required = 3.13
```
- **MUST NOT** ship `is_risky = false` for built-in risky commands, flip `enable_risky_command_check*` in `web.conf` (forbidden by `check_web_conf`), or document doing so. [src: safeguards, appinspect]
- **MUST** `check_runshellscript_command`, `check_transforms_conf_for_external_cmd`, `check_for_run_script_alert_action`, `check_for_sched_saved_searches_action_script_filename`, `check_for_saved_searches_populate_lookup`: no `runshellscript`, no external-command transforms, no script alert actions. [src: appinspect]
- **SHOULD** Do not ship saved searches or macros that contain risky commands unless essential. Document each, and avoid them in dashboard base searches, since chained searches trigger the dialog for each dependent search. [src: safeguards]
- **MUST** Do not build your own safeguard check or SPL denylist; run SPL as the caller so capabilities (`run_custom_command`, `run_dump`, `run_sendalert`) and index ACLs apply. [src: safeguards, svd-2025-1210]
- **INFO** Post-process searches via REST containing a risky command return HTTP 403 `risky_command` unless the client sends `check_risky_command=false`; set it only after review, never as a blanket default in app code. [src: safeguards]

---

## 7. Outbound network

- **MUST** (Cloud) All outgoing communication is encrypted and goes over HTTPS on TCP 443. No UDP, no insecure HTTP, no access to the metadata address `169.254.169.254`. [src: cloudready]
- **MUST** `check_for_supported_tls`, `check_for_insecure_http_calls_in_python`, `check_for_python_udp_network_communications`, `check_inputs_conf_for_ssl`. [src: appinspect]
- **MUST** Verify certificates and hostnames. Never `verify=False`, `ssl._create_unverified_context`, `CERT_NONE`, `check_hostname = False`, or a silent fallback to HTTP. Add-on Builder < 4.1.2 and CloudConnect SDK < 3.1.3 fell back to HTTP after HTTPS failure; Kafka connector and SOAR had certificate-validation bugs; Splunk itself shipped Python 3 without CA validation by default in 2022. [src: svd-2023-0213, svd-2026-0808, svd-2022-0601]
- **SHOULD** Offer a configurable CA bundle path (`requests.get(url, verify=ca_path, timeout=30)`) for private PKI, default to the system store; fail closed. Always set timeouts and response-size limits. [inference]
- **SHOULD** Support the proxy settings the admin configures; store proxy credentials in `storage/passwords` and never put them in the URL you log (Add-on Builder leaked proxy creds). [src: svd-2024-0111]
- **MUST** URLs that come from user config go through the allow-list gate in section 4, including after redirects.
- **MUST** No telemetry or phone-home in Splunk Web apps (`check_telemetry_*`); for server-side code, send nothing out of the deployment without explicit admin opt-in and documentation. [src: cloudready, appinspect; opt-in rule is inference]
- **MUST** Do not download and execute code or update the app from the network (inference from `check_for_viruses` and from the Cloud-ready rule against unmarshalling data from untrusted sources). [src: cloudready]
- **MUST** `check_workflow_actions_link_uri_does_not_use_http_protocol` for links; `check_for_sensitive_info_in_url` for secrets. [src: appinspect]

---

## 8. File system, process, logging

### 8.1 File system
- **MUST** (Cloud) Do not access files or directories outside the app directory. Allowed: read-only `$SPLUNK_HOME`; no access to `$SPLUNK_HOME/etc/{passwd,opasswd,auth,users}` or user-specific conf files; write to `$SPLUNK_HOME/var/log/splunk/<appName>/<logName>.log` or `$SPLUNK_HOME/var/log/splunk/<appName>.log`, `$SPLUNK_HOME/etc/<appName>/local` and `/lookups`; restricted shared `/tmp` and `$SPLUNK_HOME/var/run` for Splunk artifacts. `$SPLUNK_HOME` is read-only for an app; do not change OS environment variables. [src: cloudready, cloudvetting]
- **MUST NOT** read `/etc/shadow`, run `top`/`btool` to harvest system info, or collect infrastructure data. [src: cloudvetting]
- **MUST** Temporary files: create a directory under the search's dispatch directory with `tempfile.mkdtemp(dir=dispatch_dir)`; `/tmp` and `$TMPDIR` are ruled out. For v2 commands the path is `searchinfo.dispatch_dir`. [src: csc-security]
- **MUST** Persist settings through the REST API (KV Store or conf endpoints), never by editing `.conf` files directly; direct edits are not replicated in a search head cluster. [src: csc-security]
- **MUST** Packaging: no files outside the app folder, no hidden files, no `__MACOSX`, no `.pyc`/`.pyo`; execute bits only inside `bin/` (`check_for_bin_files`); file mode owner read/write. [src: appinspect, cloudvetting]
- **Python builtins (Cloud)** The cloud-ready page forbids scripts the built-in functions `open`, `eval`, `execfile` and `file`, and requires `import` in place of `__import__`. In practice apps open their own files; treat `open` as a review flag, confine it to the allowed paths above, and never `eval`/`exec`/`execfile`/`__import__` data. [src: cloudready]

### 8.2 Process
- **MUST** (Cloud) No `sudo`/`su`/`useradd`/`groupadd`, no reverse shell, no destructive shell commands, no root escalation, no custom Python interpreter. [src: cloudvetting, cloudready, appinspect: `check_destructive_commands`, `check_for_root_privilege_escalation`, `check_for_custom_python_interpreters`]
- **SHOULD** Use threading and processes sparingly and clean up child processes, memory and file handles (`check_for_possible_threading`). [src: appinspect, cloudvetting]
- **SHOULD** Keep the source or a reproducible build recipe for every bundled native binary, run it with least privilege, and avoid setuid and writable search paths. Splunkbase requires binary content to be what it claims to be; a binary nobody can rebuild cannot be shown to be. (App for Stream `streamfwd` local privilege escalation.) [src: svd-2023-0607, splunkbase-std]
- **INFO** `check_aarch64_compatibility`, `check_idx_binary_compatibility` for binary builds. [src: appinspect]

### 8.3 Logging
- **MUST** Log to `$SPLUNK_HOME/var/log/splunk/<app>.log` (SDK logger), not stdout noise; never log secrets, tokens, session keys, authorization headers, request bodies, full URLs with query strings, `kwargs`/config dicts, stored credentials or PII. [src: cloudready, svd-2024-0111]
- **SHOULD** Log metadata only (user, action, object id, result, status code). Redact exception text from HTTP libraries that embed URLs. Cap log level DEBUG to explicit opt-in and still redact. [inference]
- **SHOULD** Strip CR/LF from logged user data. [src: svd-2023-0810; inference]
- **INFO** Anyone who can search `_internal` reads these logs (by default admin only). [src: svd-2025-1105]

---

## 9. Supply chain

- **MUST** Vendor every dependency into `lib/` (or `bin/lib`), pin exact versions in a lock file, keep the inventory in the repo, and rescan at every release. App-level advisories repeatedly list third-party updates (Kafka, Snowflake, Microsoft SQL Server, Azure SQL, Juniper SRX apps, Infrastructure Monitoring add-on, AWS add-on, Splunk SDK for JavaScript; SOAR "RCE through Python Dependencies"). [src: svd-2025-0412, svd-2025-0416, svd-2025-0312, svd-2023-1101, svd-2026-1108]
- **MUST** Keep SDKs current: `check_python_sdk_version`, `check_python_httplib2_version`, `check_javascript_sdk_version`, `check_for_vulnerable_javascript_library_usage`, `check_for_camel_jars`. AppInspect 4.4.1 fails a `splunk-sdk` older than 2.0.2 and warns below 3.0.0; `httplib2` must be at least 0.19.1; the JavaScript SDK at least 2.0.0. These floors move, so re-run AppInspect at every release. [src: appinspect-src, appinspect]
- **MUST** If your add-on embeds Splunk's CloudConnect SDK, upgrade to >= 3.1.3 and republish; third-party Splunkbase apps had to ship fixed versions themselves. [src: svd-2023-0213]
- **SHOULD** Scan Python dependencies with `pip-audit` or equivalent and JS with `npm audit`/retire; Splunk's guidance is to keep every third-party component current and free of known CVEs. [src: secure-dev]
- **MUST** No compiled artefacts of unknown origin: no `.pyc`/`.pyo`, no unreviewed binaries (`check_for_compiled_python`, `check_for_viruses`). [src: appinspect, splunkbase-std]
- **MUST NOT** self-update, fetch plugins at runtime, or install packages at runtime (inference; unmarshal/RCE rules). [src: cloudready]
- **SHOULD** Make the app disable-able cleanly: advisory mitigations for app bugs are usually "disable the app", so it must not break core features. [src: svd-2025-0307, svd-2025-0302]
- **SHOULD** Publish a security contact and fix path; Splunkbase apps with advisories must publish updated versions. [src: svd-2023-0213]

---

## 10. LLM features (splunklib.ai)

Details in `ai-and-mcp.md`. Source: the SDK README on the `develop` branch (not a dev.splunk.com page); it may change. [src: ai-readme]
- **MUST** Store model API keys in `storage/passwords` (section 2), not in conf or code. The README's `api_key="SECRET"` samples are placeholders and the README gives no storage guidance, so this is inference from section 2.
- **SHOULD** Pass untrusted data (events, alerts, user text) with `agent.invoke_with_data(instructions=..., data=...)` or `create_structured_prompt` so instructions and data are separated, which lowers the risk of prompt injection. [src: ai-readme]
- **SHOULD** Add `detect_injection` and `truncate_input` through middleware as opt-in guards; defaults apply 200 000 tokens, 100 steps, 600 s per invoke, and system-prompt hardening. [src: ai-readme]
- **MUST** Allow-list tools: a remote tool is available only after it has been put on the allow-list on purpose (`ToolSettings`, `RemoteToolSettings`, `LocalToolSettings`, `ToolAllowlist(names=[...], tags=[...])`). Give the fewest tools and no tool that writes data, deletes, sends or executes without a human gate. [src: ai-readme]
- **SHOULD** Treat tool and subagent results as data. The SDK README says its defenses do not rule out every attack; validate results from external systems; least privilege. [src: ai-readme]
- **MUST** Run agent-initiated SPL as the end user (no `nobody`, no system token) and keep SPL safeguards in play; do not rely on an in-app command allow-list: MCP Server's `run_splunk_query` allowlist was bypassed with subsearches. [src: svd-2025-1210, safeguards]
- **MUST NOT** deserialise model files (pickle) from users (AI Toolkit CVE-2026-76395), shell out with dynamic strings (CVE-2026-20266), or ship default credentials (CVE-2026-76392). [src: svd-2026-0808, svd-2026-0614]
- **SHOULD** Log tool names, call ids and status only; never prompts, message content, system prompts or PII ("avoid logging message content"). [src: ai-readme]

---

## 11. Sources

Pages read while writing this file (2026-12-21). The full bibliography with licences is in `sources.md`.

| Tag | URL |
|---|---|
| secret-dev | https://dev.splunk.com/enterprise/docs/developapps/manageknowledge/secretstorage/ (and `/secretstoragerest`, `/secretstoragepython`) |
| secret-dev-rbac | https://dev.splunk.com/enterprise/docs/developapps/manageknowledge/secretstorage/secretstoragerbac |
| rest-ref | https://help.splunk.com/en/splunk-cloud-platform/rest-api-reference/10.2.2510/access-endpoints/access-endpoint-descriptions (Splunk Cloud copy, storage/passwords) |
| caps-table | https://help.splunk.com/en/splunk-enterprise/administer/manage-users-and-security/10.2/manage-splunk-platform-users-and-roles/define-roles-on-the-splunk-platform-with-capabilities |
| secret-deploy | https://help.splunk.com/en/splunk-enterprise/administer/manage-users-and-security/10.2/install-splunk-enterprise-securely/deploy-secure-passwords-across-multiple-servers |
| passwords-conf, commands-conf, web-conf, web-features, limits-conf, restmap, inputs-conf | `https://help.splunk.com/en/splunk-enterprise/administer/admin-manual/10.4/configuration-file-reference/10.4.1-configuration-file-reference/<file>.conf` (passwords, commands, web, web-features, limits, restmap, inputs); authorize.conf from the same path (used for the capability spec text) |
| safeguards | https://help.splunk.com/en/splunk-enterprise/administer/manage-users-and-security/9.4/best-practices-for-splunk-platform-security/spl-safeguards-for-risky-commands |
| tokens | https://help.splunk.com/en/splunk-enterprise/create-dashboards-and-reports/simple-xml-dashboards/10.4/drilldown-and-dashboard-interactivity/token-usage-in-dashboards |
| simplexml-ref | https://help.splunk.com/en/splunk-enterprise/create-dashboards-and-reports/simple-xml-dashboards/10.2/simple-xml-reference |
| jquery | https://help.splunk.com/en/splunk-enterprise/create-dashboards-and-reports/simple-xml-dashboards/10.4/manage-and-share-dashboards/manage-dashboards-that-need-jquery-updates |
| jquery-dev | https://dev.splunk.com/enterprise/docs/developapps/visualizedata/updatejquery |
| dtdl | https://help.splunk.com/en/data-management/splunk-enterprise-admin-manual/10.4/administer-splunk-enterprise-with-splunk-web/configure-dashboards-trusted-domains-list |
| dtdl-blog | https://www.splunk.com/en_us/blog/platform/improving-security-updates-to-classic-simplexml-dashboards-containing-external-links-or-content.html |
| cloudready | https://dev.splunk.com/enterprise/docs/planapps/cloudready |
| cloudvetting | https://dev.splunk.com/enterprise/docs/releaseapps/cloudvetting |
| csc-security | https://dev.splunk.com/enterprise/docs/devtools/customsearchcommands/securityresponsibilities |
| appinspect | https://dev.splunk.com/enterprise/reference/appinspect/appinspectcheck |
| ai-readme | https://raw.githubusercontent.com/splunk/splunk-sdk-python/develop/splunklib/ai/README.md |
| pentest-notes | https://kabaneridev.gitbook.io/pentesting-notes/certification-preparation/cpts-prep/web-application-attacks/attacking-common-applications/splunk-attacks (individual, not vendor) |
| advisories | `https://advisory.splunk.com/advisories/SVD-YYYY-NNNN` for: svd-2022-0601, svd-2022-0604, svd-2022-1103, svd-2022-1105, svd-2022-1109, svd-2023-0202, svd-2023-0203, svd-2023-0204, svd-2023-0209, svd-2023-0210, svd-2023-0213, svd-2023-0607, svd-2023-0608, svd-2023-0610, svd-2023-0810, svd-2023-1101, svd-2023-1104, svd-2024-0110, svd-2024-0111, svd-2024-0705, svd-2024-1002, svd-2024-1205, svd-2025-0302, svd-2025-0307, svd-2025-0312, svd-2025-0412, svd-2025-0416, svd-2025-1105, svd-2025-1204, svd-2025-1210, svd-2026-0403, svd-2026-0407, svd-2026-0614, svd-2026-0703, svd-2026-0801, svd-2026-0808, svd-2026-1001, svd-2026-1007, svd-2026-1106, svd-2026-1108, svd-2026-1110 (titles taken from the advisory archive list; pages for SVD-2022-0604, 2023-0209, 2023-0213, 2023-0608, 2023-0610, 2024-0110, 2024-0111, 2024-0705, 2024-1205, 2025-0302, 2025-0307, 2025-1105, 2025-1210, 2026-0403, 2026-0407, 2026-0614, 2026-0703, 2026-0808 read in full; the rest only from the archive list) |
| rest-access | https://dev.splunk.com/enterprise/docs/devtools/customrestendpoints/customrestmanageaccess |
| secure-dev | https://dev.splunk.com/enterprise/docs/developapps/testvalidate/securitybestpractices |
| splunkbase-std | https://dev.splunk.com/enterprise/docs/releaseapps/splunkbase/approvalcriteria |
| appinspect-src | splunk-appinspect 4.4.1 (PyPI wheel), `splunk_appinspect/default_checks/check_python_files.py` and `check_javascript_files.py`: version floors for the Python SDK, `httplib2` and the JavaScript SDK |

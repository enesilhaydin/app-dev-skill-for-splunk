# Setup pages: first-run configuration

Load this when an app needs values from the administrator before it can work: an endpoint, an account, an API token, an index. On Splunk Cloud a setup page is the only way to configure an app, because users have no shell and cannot edit conf files. For add-ons with accounts, inputs and proxy settings, let UCC generate the configuration UI instead ([ucc-framework.md](ucc-framework.md)); this file is the hand-built path.

## Contents
1. How it works
2. Files
3. app.conf wiring
4. The setup view
5. The JavaScript
6. Rules
7. Reading the values at run time
8. Silent failures and gotchas
9. Verify
10. Sources

## 1. How it works

`[ui] setup_view` names a dashboard. While `[install] is_configured` is false, opening the app redirects to that view. The view's JavaScript validates the form, writes non-secret settings to a custom conf file and secrets to `storage/passwords` through Splunk's REST API, sets `is_configured`, reloads the app and redirects to the home view. Nothing is written by Splunk on its own: the page's code flips the flag, and everything lands in the app's `local/` directory. [src: setup-dev] [src: upstream-setup]

## 2. Files

```
acme_widget/
├── default/app.conf                                  # setup_view, is_configured, reload trigger
├── default/server.conf                               # conf_replication_include.acme_widget_settings = true
├── default/data/ui/views/acme_widget_setup.xml       # the setup view
├── default/data/ui/views/acme_widget_overview.xml    # home view; the redirect target
├── default/data/ui/nav/default.xml
├── appserver/static/acme_widget_setup.js
├── README/acme_widget_settings.conf.spec             # documents the settings (not the secret)
└── metadata/default.meta
```

## 3. app.conf wiring

```ini
# default/app.conf (excerpt)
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

- **MUST** Ship `is_configured = false`. A package with it set to true fails `check_that_setup_has_not_been_performed`, and users would never see the page. [src: ai-catalog]
- **MUST** `setup_view` is the view name without extension; it resolves to `default/data/ui/views/<name>.xml`. [src: app-conf-spec] [src: upstream-setup]
- **MUST NOT** Use `default/setup.xml`. It fails `check_setup_xml` and does not work on Splunk Cloud or search head clusters. [src: ai-catalog] [src: upstream-setup]
- **MUST** The settings conf is a custom conf file, so it needs the reload trigger above, `conf_replication_include.acme_widget_settings = true` in `default/server.conf`, and a spec file ([app-structure.md](app-structure.md) section 6). [src: cloudready]

```ini
# metadata/default.meta (excerpt)
[acme_widget_settings]
access = read : [ admin, sc_admin ], write : [ admin, sc_admin ]

[views/acme_widget_setup]
access = read : [ admin, sc_admin ], write : [ admin, sc_admin ]
```

## 4. The setup view

```xml
<dashboard version="1.1" script="acme_widget_setup.js" hideEdit="true">
  <label>Acme Widget setup</label>
  <row>
    <panel>
      <html>
        <div class="acme-widget-setup">
          <p>Connect this app to your Acme Widget tenant.</p>
          <label for="acme_widget_endpoint">API endpoint (https)</label>
          <input type="text" id="acme_widget_endpoint" autocomplete="off"/>
          <label for="acme_widget_token">API token</label>
          <input type="password" id="acme_widget_token" autocomplete="off"/>
          <p>Leave the token empty to keep the one already stored.</p>
          <button id="acme_widget_save" class="btn btn-primary">Save</button>
          <div id="acme_widget_msg" role="status"></div>
        </div>
      </html>
    </panel>
  </row>
</dashboard>
```

- **MUST** Use a password input for secrets and never pre-fill it: the page must not read the stored secret back into the browser. Show "already set" instead.
- **MUST** Keep the markup static. No inline event handlers, no remote scripts, no iframes; ids with letters, digits and underscores only.

## 5. The JavaScript

Adapted from the setup-page reference in Splunk's agent skills (Apache-2.0), which follows the examples in `splunk-app-examples/setup_pages`.

```javascript
"use strict";

const APP = "acme_widget";
const NS = { owner: "nobody", app: APP, sharing: "app" };
const CONF = "acme_widget_settings";
const STANZA = "api";
const REALM = "acme_widget";
const SECRET_NAME = "api_token";

require(["jquery", "splunkjs/splunk", "splunkjs/mvc/simplexml/ready!"], function ($, splunkjs) {
    $("#acme_widget_save").on("click", save);

    async function save() {
        const endpoint = $("#acme_widget_endpoint").val().trim();
        const token = $("#acme_widget_token").val();
        const errors = [];
        if (!/^https:\/\/[A-Za-z0-9.-]+(:\d+)?(\/.*)?$/.test(endpoint)) {
            errors.push("Endpoint must be an https:// URL.");
        }
        if (errors.length) { return show(errors.join(" "), true); }

        let stage = "connecting";
        try {
            const service = new splunkjs.Service(new splunkjs.SplunkWebHttp(), NS);

            stage = "saving settings";
            await saveSetting(service, { endpoint: endpoint });

            if (token) {
                stage = "saving the token";
                await saveSecret(service, token);
            }

            stage = "marking the app as configured";
            await updateStanza(service, "app", "install", { is_configured: 1 });

            stage = "reloading the app";
            const apps = service.apps();
            await apps.fetch();
            await apps.item(APP).reload();

            show("Saved.", false);
            window.location.href = "/app/" + APP;
        } catch (err) {
            // never print the token or the full error object: it can echo the request
            show("Failed while " + stage + ". See the browser console and splunkd.log.", true);
            console.error("acme_widget setup failed while " + stage);
        }
    }

    async function saveSetting(service, properties) {
        const confs = service.configurations(NS);
        await confs.fetch();
        if (!has(confs, CONF)) { await create(confs, CONF); await confs.fetch(); }
        const file = confs.item(CONF);
        await file.fetch();
        if (!has(file, STANZA)) { await create(file, STANZA); await file.fetch(); }
        await update(file.item(STANZA), properties);
    }

    function has(collection, name) {
        return collection.list().some((entry) => entry.name === name);
    }

    async function saveSecret(service, secret) {
        const passwords = service.storagePasswords(NS);
        await passwords.fetch();
        const existing = passwords.item(REALM + ":" + SECRET_NAME + ":");   // realm:name: with trailing colon
        if (existing) {
            await update(existing, { password: secret });
        } else {
            await create(passwords, { name: SECRET_NAME, password: secret, realm: REALM });
        }
    }

    async function updateStanza(service, conf, stanza, properties) {
        const confs = service.configurations(NS);
        await confs.fetch();
        const file = confs.item(conf);
        await file.fetch();
        await update(file.item(stanza), properties);
    }

    function create(collection, params) {
        return new Promise((resolve, reject) =>
            collection.create(params, (err, entity) => (err ? reject(err) : resolve(entity))));
    }
    function update(entity, properties) {
        return new Promise((resolve, reject) =>
            entity.update(properties, (err, updated) => (err ? reject(err) : resolve(updated))));
    }
    function show(text, isError) {
        $("#acme_widget_msg").text(text).toggleClass("error", isError);   // .text(), never .html()
    }
});
```

## 6. Rules

- **MUST** Secrets go to `storage/passwords` and nowhere else: not into the settings conf, not into `app.conf`, not into KV Store, not into the URL, not into a log or the console. [src: secret-dev] [src: cloudready]
- **MUST** Save on every submit. Do not skip the save when `is_configured` is already true: administrators reopen the page (Manage Apps > Set up) to rotate a token, and a guard silently discards the new value. This is a bug in older reference examples. [src: upstream-setup]
- **MUST** Look up an existing credential by `realm:name:` (trailing colon); create it with `name`, `password`, `realm`, and update only `password` afterwards. [src: upstream-setup] [src: secret-rest]
- **MUST** Order the steps: settings, secret, `is_configured`, reload, redirect. Setting the flag first leaves a half-configured app that no longer redirects to setup. [src: upstream-setup]
- **MUST** Validate again wherever the values are used. Client-side checks are a convenience: the same conf and credential endpoints accept writes from any client with the right permissions, and the conf endpoint does not enforce the types in the spec file. [src: upstream-setup]
- **MUST** Restrict the page and the settings to administrators in `default.meta`, and include `sc_admin` next to `admin` so Cloud administrators can use it (`check_kos_are_accessible`). Writing credentials needs a role with `edit_storage_passwords`; reading them back needs `list_storage_passwords`. [src: ai-catalog] [src: caps-table]
- **SHOULD** Do not ship `default/acme_widget_settings.conf` unless there are real defaults: the conf endpoint creates the file in `local/` on first save. [src: upstream-setup]
- **SHOULD** Give the app a real home view and navigation. Without one the post-setup redirect can land in another app's shared dashboard. [src: upstream-setup]
- **SHOULD** Offer a "test connection" only through a server-side endpoint that validates the URL against an allow-list before fetching it ([rest-endpoints.md](rest-endpoints.md), [security.md](security.md) section 4). Never make the browser call the third party with the secret.
- **MUST** A test endpoint never combines a destination from the request with the stored secret. Test what the user typed (their URL with the secret they typed) or what is saved (saved URL with saved secret). An endpoint that takes `base_url` from the request and falls back to the stored token when none is sent hands that token to any host a caller names; if the endpoint has no capability, the caller can be any logged-in user. Reason: this is how a convenience button becomes a credential leak, and no tool reports it. (Found while auditing a real add-on with this skill, 2026-12-22; not from documentation.)
- **INFO** On a search head cluster, credentials written through REST replicate to all members, and the settings conf replicates because of `conf_replication_include`. Files edited by hand do not. [src: secret-deploy] [src: sh-replication]

## 7. Reading the values at run time

```python
# in a modular input, REST handler or alert action: service scoped to the app
service = client.Service(token=session_token, host="127.0.0.1", port=8089, scheme="https",
                         owner="nobody", app="acme_widget")
endpoint = service.confs["acme_widget_settings"]["api"].content.get("endpoint", "")
if not endpoint.startswith("https://"):
    raise ValueError("acme_widget is not configured: endpoint missing or not https")
token = next((c.clear_password for c in service.storage_passwords
              if c.realm == "acme_widget" and c.username == "api_token"), None)
```

Read the conf on every run instead of caching it: `reload.<conf> = simple` tells Splunk the code does exactly that.

Reading a credential needs a session whose user holds `list_storage_passwords`. A modular input's session normally does. Code that runs for a particular user (a REST handler, a search command, an alert action running as the search's owner) may not, and that is by design: decide deliberately how such code gets the secret (a dedicated role holding the capability, or one narrowly scoped endpoint that performs the privileged call after checking the caller) and test it with a non-admin user on the target version.

## 8. Silent failures and gotchas

| Symptom | Cause | Fix |
|---|---|---|
| App never shows the setup page | `setup_view` misspelt, view not readable by the role, or `is_configured` already true in `local/app.conf` from an earlier test | `btool app list --debug --app=<app>`; remove the local override |
| Page returns after every save | The `is_configured` update failed (role lacks write on the app) | Check the browser console and the user's role |
| New token ignored on resubmission | Save skipped because the app was already configured | Always save |
| Secret found by the setup page but not by the input | Looked up without the app namespace, or by a different realm or name | Scoped service, same realm and name |
| Restart requested after saving | Reload trigger missing for the settings conf | `[triggers] reload.<conf> = simple` |
| Works on one cluster member only | Settings conf not in `conf_replication_include` | `default/server.conf` |
| Cloud administrators cannot open the page | ACL names `admin` only | Add `sc_admin` |

## 9. Verify

```bash
A="curl -sk --netrc-file $HOME/.netrc.splunk-dev"          # setup in debugging.md
$A "https://localhost:8089/servicesNS/nobody/acme_widget/configs/conf-acme_widget_settings/api?output_mode=json"
$A "https://localhost:8089/services/apps/local/acme_widget?output_mode=json" | grep -o '"configured":[a-z]*'
$A "https://localhost:8089/servicesNS/nobody/acme_widget/storage/passwords?output_mode=json&search=acme_widget" | grep -o '"realm":"[^"]*"'
grep -rn "api_token\|<the test token>" $SPLUNK_HOME/etc/apps/acme_widget/local/ --include=*.conf    # only passwords.conf, encrypted
```

```spl
index=_internal (source=*splunkd.log OR source=*web_service.log OR source=*acme_widget*.log) "<the test token>"
```

The last search must return nothing. Also submit the page twice (rotation works), submit it as a non-admin (refused), and confirm with `splunk-appinspect` that `is_configured` and `setup.xml` checks pass.

## 10. Sources

| Tag | Source |
|---|---|
| setup-dev | https://dev.splunk.com/enterprise/docs/developapps/manageknowledge/setuppage |
| secret-dev, secret-rest | https://dev.splunk.com/enterprise/docs/developapps/manageknowledge/secretstorage (and `/secretstoragerest`) |
| secret-deploy | Securing Splunk Enterprise, "Deploy secure passwords across multiple servers" (help.splunk.com) |
| sh-replication | https://help.splunk.com/en/splunk-enterprise/administer/distributed-search/10.4/update-search-head-cluster-members/configuration-updates-that-the-cluster-replicates |
| caps-table | Securing Splunk Enterprise, "Define roles on the Splunk platform with capabilities" (help.splunk.com) |
| app-conf-spec | https://help.splunk.com/en/splunk-enterprise/administer/admin-manual/10.4/configuration-file-reference/10.4.1-configuration-file-reference/app.conf |
| cloudready | https://dev.splunk.com/enterprise/docs/planapps/cloudready |
| ai-catalog | https://dev.splunk.com/enterprise/reference/appinspect/appinspectcheck |
| upstream-setup | Splunk agent skills, `skills/splunk-setup-page-builder` (`SKILL.md`, `references/setup-page.js`, `references/appinspect-checklist.md`; Apache-2.0, commit 0b73ff9). The JavaScript above is adapted from it. |
| examples | https://github.com/splunk/splunk-app-examples/tree/master/setup_pages |

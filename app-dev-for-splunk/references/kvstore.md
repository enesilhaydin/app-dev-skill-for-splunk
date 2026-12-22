# KV Store collections in apps

Load this when an app needs mutable state: checkpoints, per-record lookups that change often, UI state, small application data. It covers defining a collection, using it as a lookup, reading and writing it from code, permissions, cluster behaviour and limits. Secrets never go here: they belong in `storage/passwords` ([security.md](security.md) section 2).

## Contents
1. KV Store or CSV lookup
2. Defining a collection
3. Using it as a lookup
4. REST and SDK access
5. Permissions and ownership
6. Search head clusters, indexers, backup
7. Limits
8. Silent failures and gotchas
9. Verify
10. Sources

## 1. KV Store or CSV lookup

| Need | Choose | Why |
|---|---|---|
| Small table, rarely changes, must be usable in distributed search on the indexers | CSV lookup in `lookups/` | Small or rarely changing data sets, and cases that require distributed search, are where a CSV lookup works well |
| Records inserted, updated or deleted individually; written by code; large | KV Store | Per-record upserts, optional type enforcement, field accelerations, REST access; a CSV needs a full rewrite for every edit |
| Modular input checkpoints, state shared by search head cluster members | KV Store | Listed by Splunk as a KV Store use case; the cluster keeps it consistent |
| Case-insensitive matching | CSV | Case-insensitive field lookups are unsupported in KV Store unless the data is all lowercase |
| Secrets, tokens, credentials | Neither | `storage/passwords` only; Cloud vetting forbids secrets in KV Store |

[src: kvstore-dev] [src: kvstore-migrate] [src: secret-dev]

KV Store lives on search heads. Lookups against it run on the search head tier unless the collection sets `replicate = true`. It is not available on universal forwarders. [src: kvstore-migrate] [src: kvstore-admin]

## 2. Defining a collection

```ini
# default/collections.conf
[acme_widget_state]
field.input = string
field.cursor = string
field.updated = time
field.count = number
field.active = bool
enforceTypes = false
accelerated_fields.by_input = {"input": 1}
replicate = false
```

| Setting | Values and default | Notes |
|---|---|---|
| stanza name | collection name | App-scoped; prefix with the app id. A stanza with no settings is a valid collection. |
| `field.<name>` | `number`, `bool`, `string`, `time` | Optional. Without it the type is inferred from the JSON written. |
| `enforceTypes` | boolean, default false | true: an insert with a wrong type fails. false: only the invalid field is dropped. |
| `accelerated_fields.<name>` | JSON, e.g. `{"a": 1, "b": -1}` | Index for queries. Invalid JSON is ignored. Field order matters: `{"a":1,"b":1}` speeds `a` and `a`+`b`, not `b` alone. A compound acceleration must not contain more than one array field, or KV Store does not start. `_key` is always accelerated. |
| `replicate` | boolean, default false | true ships the collection to indexers in the knowledge bundle so lookups work there. Use only for small collections. |
| `profilingEnabled`, `profilingThresholdMs` | false, 1000 | Slow-operation logging. |

[src: collections-spec]

- **MUST** The boolean type is spelled `bool`. `field.x = boolean` fails `check_collections_conf_for_specified_name_field_type`. [src: ai-catalog]
- **MUST** Define collections in the app (`default/collections.conf`). Collections exist only at app level, never per user: the `etc/apps/<app>/<default|local>` directory is the only place where one can be defined. [src: kvstore-rest]
- **INFO** `_key` holds the record id (generated when you do not supply one) and `_user` the owning user; both are reserved. [src: kvstore-admin]
- **INFO** After adding or changing `collections.conf`, restart (or reload the configuration) before using the collection. [src: kvstore-lookup-cloud]

## 3. Using it as a lookup

```ini
# default/transforms.conf
[acme_widget_state_lookup]
external_type = kvstore
collection = acme_widget_state
fields_list = _key, input, cursor, updated, count
```

```spl
| inputlookup acme_widget_state_lookup where input="prod"
... | lookup acme_widget_state_lookup input OUTPUT cursor updated
... | outputlookup acme_widget_state_lookup append=true key_field=_key
```

- **MUST** List every field a search should see in `fields_list`; include `_key` when searches must update specific records. `case_sensitive_match` defaults to true. [src: kvstore-lookup-cloud] [src: transforms-spec]
- **INFO** `filter = (count>500) AND (input="p*")` on the lookup definition pre-filters records. [src: transforms-spec]
- **SHOULD** Treat `| outputlookup` as a write operation: it is on the risky-command list, replaces the whole collection unless `append=true`, and makes a running KV Store backup fail when used without `append`. [src: safeguards] [src: kvstore-lookup-cloud]

## 4. REST and SDK access

| Endpoint (under `/servicesNS/nobody/<app>/`) | Methods | Purpose |
|---|---|---|
| `storage/collections/config` | GET, POST | List or create collections |
| `storage/collections/config/<collection>` | GET, POST, DELETE | Read, change, delete the definition |
| `storage/collections/data/<collection>` | GET, POST, DELETE | Query, insert one record, delete all (or matching) records |
| `storage/collections/data/<collection>/<key>` | GET, POST, DELETE | One record by `_key` |
| `storage/collections/data/<collection>/batch_save` | POST | Insert or replace many records |

[src: kvstore-rest] A record is written whole: no partial update is available, array append included, and a write must set the entire document. Duplicate keys are rejected.

```python
# inside a script that already has a session-key-backed service
from splunklib import client

service = client.Service(token=session_token, host="127.0.0.1", port=8089, scheme="https",
                         owner="nobody", app="acme_widget")
collection = service.kvstore["acme_widget_state"]

collection.data.batch_save({"_key": "prod", "input": "prod", "cursor": "2026-12-21T10:00:00Z"})
record = collection.data.query_by_id("prod")           # raises HTTPError 404 when missing
collection.data.update("prod", {**record, "cursor": new_cursor})
rows = collection.data.query(query='{"input": "prod"}', limit=100)
collection.data.delete_by_id("prod")
```

- **MUST** Always address the collection in its app namespace with owner `nobody`. From the wrong namespace the collection does not exist.
- **SHOULD** Use a deterministic `_key` (input stanza, object id) and `batch_save` for upserts, so retries overwrite instead of duplicating.
- **SHOULD** For checkpoints prefer `solnlib.modular_input.checkpointer.KVStoreCheckpointer` when the app already uses solnlib ([ucc-framework.md](ucc-framework.md) section 13).
- **INFO** `/servicesNS/...` calls from browser code go through Splunk Web as `/<locale>/splunkd/__raw/servicesNS/nobody/<app>/storage/collections/data/<collection>`.

## 5. Permissions and ownership

```ini
# metadata/default.meta
[collections/acme_widget_state]
access = read : [ * ], write : [ admin, sc_admin ]
export = none
```

- **MUST** Decide read and write access for every collection. A collection inherits the app's global access when it has no stanza; if app users may write, every user can change every record. Whether the `collections/<name>` stanza form is honoured is not spelled out in the fetched docs (the Cloud-ready guide does list `[collections]` as an exportable type): confirm with `.../storage/collections/config/<name>/acl` after install. [src: cloudready] [src: kvstore-rest]
- **MUST** Records are shared, not private. With owner `nobody` a record belongs to no particular user: Splunk Secure Gateway shipped a bug in which a low-privileged user could edit and delete other users' rows. If rows belong to users, store the owner in the record, and read and write through an endpoint or command that enforces it; do not let browser code write the collection directly. [src: svd-2025-0307]
- **MUST NOT** Store secrets, tokens or session material. A Splunk-built app received an advisory for clear-text credentials in its KV Store. [src: svd-2026-0808] [src: secret-dev]
- **SHOULD** Keep collections unexported (`export = none`) unless another app must read them.

## 6. Search head clusters, indexers, backup

- **INFO** In a search head cluster a write on any member is delegated to the KV Store captain, and reads stay local, so all members converge without the app doing anything. This is why state belongs here and not in files under the app directory. [src: kvstore-admin]
- **INFO** Collections are not sent to indexers unless `replicate = true`; without it a lookup on the collection is not available there, although `| lookup local=true ...` forces it to run on the search head. [src: collections-spec]
- **MUST** The collection definition must exist in the same app before data is restored: the restored KV Store data is lost if the collection's `collections.conf` is created only after the restore. Renaming the app or the collection orphans its data, so treat both as part of the upgrade path. [src: kvstore-backup]
- **INFO** Administrators back up with `splunk backup kvstore` (Enterprise only); the REST endpoints `kvstore/backup/create` and `kvstore/backup/restore` are Enterprise only as well. If the app holds data users care about, document how to export it (`| inputlookup <lookup> | outputcsv` or the REST data endpoint). [src: kvstore-backup] [src: kvstore-rest]
- **INFO** KV Store listens on port 8191 by default. [src: kvstore-admin]

## 7. Limits

Defaults from `limits.conf [kvstore]` (an app may not ship `limits.conf`, so design within them): 50,000 rows per query (`max_rows_per_query`), 1,000 documents per batch save, 50 MB per batch save and per result, 10 accelerations per collection with at most 10 fields each. Page through large reads with `limit` and `skip`, and write in batches of at most 1,000. [src: limits-spec] [src: cloudready]

## 8. Silent failures and gotchas

| Symptom | Cause | Fix |
|---|---|---|
| 404 for a collection that is defined | Wrong namespace (owner or app), or Splunk not reloaded after adding `collections.conf` | `/servicesNS/nobody/<app>/...`; restart |
| Field missing after insert | `enforceTypes = false` dropped a value of the wrong type | Fix the type, or enforce and handle the error |
| KV Store does not start after an install | Compound acceleration over two array fields | One array field per acceleration |
| Lookup returns nothing in a distributed search | Collection not replicated to indexers | `replicate = true` for small collections, or `local=true` |
| Lookup cannot update records | `_key` not in `fields_list` | Add it |
| Only 50,000 rows come back | Query limit | Page with `limit`/`skip` |
| AppInspect failure on `collections.conf` | `field.x = boolean` | `bool` |
| Data gone after restore or after renaming the app | Definition missing or under a different app at restore time | Ship the definition first; never rename |
| One user's rows changed by another | No ownership check; shared `nobody` data | Section 5 |

## 9. Verify

```bash
A="curl -sk --netrc-file $HOME/.netrc.splunk-dev"          # setup in debugging.md
$A "https://localhost:8089/servicesNS/nobody/acme_widget/storage/collections/config/acme_widget_state?output_mode=json"
$A "https://localhost:8089/servicesNS/nobody/acme_widget/storage/collections/config/acme_widget_state/acl?output_mode=json"
$A -H 'Content-Type: application/json' -d '{"_key":"t1","input":"t1","cursor":"x"}' \
   "https://localhost:8089/servicesNS/nobody/acme_widget/storage/collections/data/acme_widget_state"
$A "https://localhost:8089/servicesNS/nobody/acme_widget/storage/collections/data/acme_widget_state/t1"
```

```spl
| inputlookup acme_widget_state_lookup | head 5
| rest /services/kvstore/status splunk_server=local | table current.status
```

Repeat the write as a user with only the `user` role and confirm it is refused when it should be. On a search head cluster, write on one member and read on another.

## 10. Sources

| Tag | Source |
|---|---|
| collections-spec, transforms-spec, limits-spec | https://help.splunk.com/en/splunk-enterprise/administer/admin-manual/10.4/configuration-file-reference/10.4.1-configuration-file-reference/ (`collections.conf`, `transforms.conf`, `limits.conf`) |
| kvstore-dev | https://dev.splunk.com/enterprise/docs/developapps/manageknowledge/kvstore |
| kvstore-migrate | https://dev.splunk.com/enterprise/docs/developapps/manageknowledge/kvstore/migrateyourappfromusingcsv |
| kvstore-rest | https://dev.splunk.com/enterprise/docs/developapps/manageknowledge/kvstore/usetherestapitomanagekv and the KV Store endpoint descriptions in the REST API Reference (help.splunk.com) |
| kvstore-admin | Admin Manual, "About the app key value store" (help.splunk.com) |
| kvstore-backup | Admin Manual, "Back up and restore KV store" (help.splunk.com) |
| kvstore-lookup-cloud | Splunk Cloud Platform Knowledge Manager Manual, "Configure KV Store lookups" (help.splunk.com) |
| safeguards | https://help.splunk.com/en/splunk-enterprise/administer/manage-users-and-security/9.4/best-practices-for-splunk-platform-security/spl-safeguards-for-risky-commands |
| secret-dev | https://dev.splunk.com/enterprise/docs/developapps/manageknowledge/secretstorage |
| cloudready | https://dev.splunk.com/enterprise/docs/planapps/cloudready |
| ai-catalog | https://dev.splunk.com/enterprise/reference/appinspect/appinspectcheck |
| svd-2025-0307, svd-2026-0808 | https://advisory.splunk.com/advisories/SVD-2025-0307 , https://advisory.splunk.com/advisories/SVD-2026-0808 |
| SDK calls | `splunklib/client.py` in https://github.com/splunk/splunk-sdk-python (`KVStoreCollections`, `KVStoreCollectionData`) |

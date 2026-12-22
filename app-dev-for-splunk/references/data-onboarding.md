# Data onboarding: add-on engineering for a data source

Load this when building or reviewing the part of an app that makes a data source usable: sourcetypes, parsing, field extraction and CIM mapping, usually packaged as an add-on (TA). It ends with Splunk's Gold Standard for add-ons as a checklist. Collection itself is in [inputs.md](inputs.md) and [ucc-framework.md](ucc-framework.md); search-time object syntax in [knowledge-objects.md](knowledge-objects.md); which tier gets what in [deployment-topology.md](deployment-topology.md).

## Contents
1. Naming
2. Parsing: the settings every sourcetype defines
3. Which tier applies each setting
4. Index time versus search time
5. CIM mapping workflow
6. Sample data and what not to ship
7. The Gold Standard as a checklist
8. Silent failures and gotchas
9. Verify
10. Sources

## 1. Naming

- **MUST** Splunkbase name and `[ui] label` are the same text, 5 to 80 characters, in the form `<Company or brand> <solution> (App | Add-on | Connector) [for <third-party technology>]`, for example "Acme Add-on for Widget Cloud". It must not start with "Splunk" unless Splunk built it, and not be of the form "... for Splunk". [src: naming] [src: app-conf-spec]
- **MUST** The app id equals the folder name. Characters every source accepts: letters, digits and underscore, starting with a letter. The `app.conf` spec also allows a dot, the Cloud-ready guide and the Splunkbase standard also allow a hyphen; `TA-<name>` ids use it and are accepted. [src: app-conf-spec] [src: cloudready] [src: splunkbase-std]
- **INFO** For Enterprise Security to import the add-on's knowledge objects, the id must start with `TA-`, `SA-` or `DA-ESS-`. `Splunk_TA_`, `Splunk_SA_` and `Splunk_DA-ESS_` are reserved for Splunk. The `TA-` prefix for add-ons in general is convention. [src: cloudready]
- **SHOULD** Sourcetypes: `vendor:product:technology:format`, as short as stays unique, for example `acme:widget:audit`. Drop the segments that do not apply. The colon structure lets users search `sourcetype=acme:*`. [src: sourcetypes]
- **MUST** No `<>?&#[]/` or `::` in sourcetype names, and never redefine a built-in or pretrained sourcetype (`check_props_conf_has_no_prohibited_characters_in_sourcetypes`, `check_that_no_configurations_of_default_source_type_in_props_conf`). [src: ai-catalog]

## 2. Parsing: the settings every sourcetype defines

Left alone, Splunk guesses event boundaries and timestamps. Guessing is slow and occasionally wrong in ways nobody notices until a search misses data. Define them.

```ini
# default/props.conf
[acme:widget:audit]
# --- parsing (first full Splunk instance on the data's path) ---
SHOULD_LINEMERGE = false
LINE_BREAKER = ([\r\n]+)
TRUNCATE = 10000
TIME_PREFIX = "timestamp"\s*:\s*"
TIME_FORMAT = %Y-%m-%dT%H:%M:%S.%3N%z
MAX_TIMESTAMP_LOOKAHEAD = 32
# --- universal forwarder ---
EVENT_BREAKER_ENABLE = true
EVENT_BREAKER = ([\r\n]+)
# --- search time (search head) ---
KV_MODE = json
```

| Setting | Default | Why set it |
|---|---|---|
| `LINE_BREAKER` | `([\r\n]+)` | Needs a capturing group; the text in group 1 is discarded and separates events. For multi-line events, write the boundary into the regex instead of merging lines afterwards. |
| `SHOULD_LINEMERGE` | `true` | Set `false`: line merging re-examines every line and is the slow path. |
| `TRUNCATE` | `10000` bytes | Events longer than this are cut. Raise it deliberately for long events rather than discovering truncated JSON later. |
| `TIME_PREFIX` | empty | Regex after which the timestamp starts; stops Splunk from picking up some other date in the event. |
| `TIME_FORMAT` | empty | `strptime` format; removes guessing. |
| `MAX_TIMESTAMP_LOOKAHEAD` | `128` | Characters to read after `TIME_PREFIX`; keep it tight. |
| `TZ` | none | Only when the source writes no offset. |
| `EVENT_BREAKER_ENABLE`, `EVENT_BREAKER` | `false`, `([\r\n]+)` | Let a universal forwarder split the stream on event boundaries so data spreads across indexers. |
| `KV_MODE` | `auto` | Search time only: `json`, `xml`, `none`, `auto`. Set `none` when `INDEXED_EXTRACTIONS` already extracted the fields, or they appear twice. |

[src: props-spec] The Gold Standard asks for exactly this set: `SHOULD_LINEMERGE = false`, `LINE_BREAKER`, `TRUNCATE`, `EVENT_BREAKER_ENABLE = true` with `EVENT_BREAKER`, explicit time parsing (`TIME_FORMAT`, `TIME_PREFIX`, `MAX_TIMESTAMP_LOOKAHEAD`), and `REPORT` preferred over `EXTRACT`; where a best practice is not followed, say why in a comment in the file. [src: gold]

- **SHOULD** Anchor regular expressions, avoid greedy `.*`, prefer character classes, and comment the complex ones. [src: gold]
- **SHOULD** If a stanza name uses a wildcard pattern to cover a sourcetype family, document it and its consequence: it also applies to sourcetypes added later. [src: gold]

## 3. Which tier applies each setting

Every setting belongs on exactly one component, the first one in the deployment that handles its phase, because data passes through each phase only once. [src: pipeline]

| Phase | Settings | Applied on |
|---|---|---|
| Input | `inputs.conf`; props `CHARSET`, `NO_BINARY_CHECK`, `CHECK_METHOD`, `sourcetype` | Wherever the input runs: forwarder, heavy forwarder, indexer |
| Forwarder event breaking | `EVENT_BREAKER_ENABLE`, `EVENT_BREAKER` | Universal forwarder |
| Structured parsing | `INDEXED_EXTRACTIONS` and header settings | The forwarder that reads the file, universal forwarders included |
| Parsing | `LINE_BREAKER`, `SHOULD_LINEMERGE`, `TRUNCATE`, time settings, `TRANSFORMS-`, `SEDCMD-` and their transforms | Heavy forwarder if the data passes through one, otherwise the indexer |
| Indexing | `indexes.conf`, segmentation | Indexer |
| Search | `EXTRACT-`, `REPORT-`, `KV_MODE`, `FIELDALIAS-`, `EVAL-`, `LOOKUP-`, eventtypes, tags, lookups | Search head |

- **MUST** A sourcetype stanza usually spans tiers, so the same add-on is installed on each tier involved; each instance uses the settings of its own phase and ignores the rest. Parsing settings placed only on the indexer do nothing for data that a heavy forwarder already parsed. [src: pipeline] [src: addon-install]
- **INFO** On Splunk Cloud the platform distributes files to the right tier; on Victoria all files go to the search heads and the indexing-related ones (`props.conf`, `transforms.conf`, `indexes.conf`) also to the indexers. [src: cloud-private-apps]

## 4. Index time versus search time

- **SHOULD** Extract fields at search time. Index-time extraction costs indexing speed and disk for every event, cannot be changed for data already indexed, and Splunk's own guidance is to do knowledge-building at search time. Reserve index time for what must happen there: event breaking, timestamps, routing, masking. [src: gold] [src: index-vs-search]
- **MUST** Mask secrets and personal data at index time (`SEDCMD-` or `TRANSFORMS-` on `_raw`): once indexed in clear text, the data stays searchable. [src: props-spec]
- **SHOULD** When one transform depends on another (mask first, then route; extract, then rewrite), put them into one setting in the order they must run: `TRANSFORMS-acme = acme_mask, acme_route`. The spec defines the order inside a list (the transforms run in the order listed) and says nothing about the order between two classes; practitioners report the order of the class names, which is a habit to avoid relying on. The same goes for several `SEDCMD-<class>` settings: combine dependent replacements into one sed script. [src: props-spec]
- **SHOULD** Use `INDEXED_EXTRACTIONS` only for flat, stable, structured data that is routinely filtered on many fields. Pair it with `KV_MODE = none`, state the reason in a comment, and reconsider if index size grows by more than roughly 15 percent or ingestion slows. Do not use it for nested or changing JSON. [src: gold]
- **MUST** Document every index-time field extraction and its cost for administrators. [src: gold]
- **MUST** Treat transforms that drop or redirect events as a decision of the data owner, not of the app: `DEST_KEY = queue` with `FORMAT = nullQueue` deletes events before indexing, and `DEST_KEY = _MetaData:Index`, `MetaData:Host`, `MetaData:Source` or `MetaData:Sourcetype` rewrites where they go and what they are called. Ship such a transform only when it is the app's stated purpose, bound to the app's own sourcetype, described in the README, and never attached to a sourcetype the app does not own. They work only on the tier that parses. `lint_app.py` reports them as CONF017. [src: upstream-ingest] [src: cloudready]
- **INFO** An app's `indexes.conf` does not guarantee retention: frozen buckets are deleted unless an archive action is configured, and a size limit can freeze data before the age limit does. Leave retention to the administrator and say what the app expects. [src: upstream-index]
- **INFO** For an add-on that sends to the HTTP Event Collector, a 2xx response is not proof that the event was indexed. Test with a unique marker and find it by search. Typical answers: 400 bad payload or channel, 401 token disabled or unknown, 403 index not allowed for the token, 429 and 503 busy or unavailable. [src: upstream-hec]

## 5. CIM mapping workflow

Normalisation to the Common Information Model happens at search time: making the data conform to the CIM is not a concern of the parsing or indexing phase. [src: cim-normalize]

1. Choose the data models that match what the events describe. A matching field name alone is not a reason to put events into a model.
2. Create event types that select the relevant events, then tag them with the tags the data model's datasets require. Tags do the selecting, because many models share field names.

```ini
# default/eventtypes.conf
[acme_widget_authentication]
search = sourcetype=acme:widget:audit action IN ("login", "logout", "login_failed")

# default/tags.conf
[eventtype=acme_widget_authentication]
authentication = enabled
```

3. Produce the model's fields, recommended fields first, in this order of preference: field alias when the value is right and only the name differs, calculated field when the value needs transforming, lookup when a code must become a CIM value or `vendor`/`product` must be added. Field names must match the model exactly.

```ini
# default/props.conf (search time)
[acme:widget:audit]
FIELDALIAS-acme_widget_src = client_ip AS src
EVAL-acme_widget_action = case(action=="login", "success", action=="login_failed", "failure", true(), action)
EVAL-acme_widget_vendor_product = "Acme Widget"
LOOKUP-acme_widget_severity = acme_widget_severity_lookup code OUTPUTNEW severity
```

4. Verify: tags present (`tag::eventtype` in the field list), fields populated, then check against the model in Datasets or Pivot. [src: cim-normalize]

- **SHOULD** Map against a current CIM version; the Gold Standard tolerates about a year of lag. Document which sourcetype maps to which data model in a table. Mapping every sourcetype is optional, documenting all of them is not. [src: gold]
- **MUST** Remember the search-time order: extractions, then aliases, then calculated fields, then lookups, then event types and tags. An `EVAL-` cannot use a lookup's output, and calculated fields in one stanza do not see each other. [src: sequence]
- **SHOULD** Keep event type searches cheap and scoped by sourcetype: every search evaluates them.

- **SHOULD** Check the mapping on an instance with the datasets of the CIM Validation data model ("Missing Extractions", "Untagged Events"), and read inherited fields from the installed model's JSON instead of from a reference table. [src: upstream-cim]

## 6. Sample data and what not to ship

- **SHOULD** Keep sanitised sample events in the repository, outside the package or under a test directory, and drive tests from them. `pytest-splunk-addon` generates and ingests samples itself from `pytest-splunk-addon-data.conf`. [src: ptsa]
- **MUST NOT** Ship real customer data, host names, IP addresses or credentials in samples (`check_hostnames_and_ips`). [src: ai-catalog]
- **SHOULD** Do not ship `indexes.conf` in an add-on. Which index data goes to, and its retention and sizing, are the administrator's decisions; the Packaging Toolkit leaves `default/indexes.conf` out of packages by default, and Cloud restricts the file heavily. Provide an index macro for searches and let inputs take the index from their configuration. [src: slim-cli] [src: cloudready]
- **MUST** Lookups: only `.csv`, `.csv.gz`, `.csv.tgz`, `.kmz`; every file referenced by a lookup definition; UTF-8; consistent column count; at least two columns; no spaces around commas; names prefixed with the add-on name. [src: gold]

## 7. The Gold Standard as a checklist

Splunk publishes the practices it measures its own add-ons against. Mandatory items are the baseline; an add-on counts as compatible when it also earns at least 20 percent of the optional points. It is guidance, not a certification. [src: gold-assess]

| Area | Mandatory | Optional (weight) |
|---|---|---|
| Development | Built with UCC; custom conf files in `server.conf` replication and in `app.conf` triggers; lookup best practices; Splunk credential storage; works in IPv6-only environments; passes AppInspect CLI and API; latest CIM; saved-search best practices; `INDEXED_EXTRACTIONS` used with care | Latest UCC version (12); configuration validation (6); explicit time parsing (6); `props.conf` best practices (5); standard logging format (3); current dependencies (3); KV Store for state (3); sourcetypes mapped to data models (3); current vendor product versions (2) |
| Testing | Automated modular input tests; `btool` validation of configuration | Unit tests (3); knowledge-object tests (3); portability across architectures (3); upgrade testing (3); functional tests for scripted inputs (3); UI tests (2) |
| Maintenance | none | Monitoring and alerting (5); OSS, SAST and DAST scanning (2); FedRAMP/FIPS-compatible cryptography (2); documented regular expressions (2) |
| Documentation | Vendor product compatibility matrix; install, configure, upgrade and migration guides; all sourcetypes with mapping tables; troubleshooting guide | Saved searches documented (3); wildcard stanzas documented (3); index-time extractions documented (3) |

[src: gold-assess] [src: gold] Saved-search practice named there: no `index=*`, no all-time ranges, macros for the index, and never shared globally (`[savedsearches] export = none`). Using a UCC release at most six feature releases old still satisfies the standard.

## 8. Silent failures and gotchas

| Symptom | Cause | Fix |
|---|---|---|
| Another app's logs suddenly get this app's sourcetype or line breaking | A `[source::...]` stanza with a loose pattern such as `...widget*.log*`: a source pattern applies to every matching path on the instance, and `props.conf` is usually exported | Make the pattern specific to the app's own files (include the app id), or set the sourcetype where the data is collected. `lint_app.py` reports it as CONF014 |
| Every JSON field shows each value twice | `INDEXED_EXTRACTIONS = json` together with search-time extraction (`KV_MODE = auto` or `json`, `AUTO_KV_JSON`) | With indexed extractions set `KV_MODE = none` on the search head (CONF014) |
| A field alias has no effect, or overwrites another field | `FIELDALIAS-x = a AS a` aliases a field to itself; two aliases write the same target (`... AS user_email` twice) | Remove self-aliases; one source per target field |
| Events merged or split wrongly although `props.conf` looks right | Parsing settings installed on a tier that does not parse this data | Section 3: put them on the heavy forwarder or indexer that sees the data first |
| Timestamps off by hours, or all events at index time | `TIME_FORMAT`/`TIME_PREFIX` do not match; no `TZ` for a source without offset | Test with real samples; set `TZ` |
| Long JSON events fail to parse | `TRUNCATE` cut them | Raise it for that sourcetype |
| Every field appears twice | `INDEXED_EXTRACTIONS` together with `KV_MODE = json` | `KV_MODE = none` |
| CIM field empty | `EVAL-` uses a lookup output, or one calculated field uses another | Reorder per the search-time sequence |
| Data model shows nothing | Event type does not match, tag missing, or objects not exported to the app that owns the model | Check `tag::eventtype`; export eventtypes, tags, props and transforms |
| Data lands only on some indexers | Universal forwarder without `EVENT_BREAKER` on a large stream | Enable it |
| Old events still unmasked | Masking is index time: it never rewrites indexed data | Fix forward; reindex if required |

## 9. Verify

```bash
$SPLUNK_HOME/bin/splunk btool props list acme:widget:audit --debug
$SPLUNK_HOME/bin/splunk btool check
```

```spl
index=<idx> sourcetype=acme:widget:audit | eval lag=_indextime-_time | stats count min(lag) max(lag) avg(lag) by date_hour
index=<idx> sourcetype=acme:widget:audit | stats count by linecount | sort - linecount
index=<idx> sourcetype=acme:widget:audit | fieldsummary | table field count distinct_count
index=<idx> tag=authentication sourcetype=acme:widget:audit | stats count by action src user
| datamodel Authentication search | search sourcetype=acme:widget:audit | head 5
```

A large or negative lag means the timestamp is wrong; `linecount` above 1 where single-line events are expected means the line breaker is wrong. Automate field and CIM checks with `pytest-splunk-addon` ([testing-and-ci.md](testing-and-ci.md)).

## 10. Sources

| Tag | Source |
|---|---|
| upstream-ingest, upstream-index, upstream-hec, upstream-cim | Splunk agent skills `ingestion-pipeline-design`, `index-and-storage-management-advisor`, `hec-setup-and-troubleshooting`, `field-extraction-and-cim-mapping` (Apache-2.0, commit 0b73ff9); statements of those skills, not official documentation |
| naming | https://dev.splunk.com/enterprise/docs/releaseapps/splunkbase/namingguidelines |
| app-conf-spec, props-spec | https://help.splunk.com/en/splunk-enterprise/administer/admin-manual/10.4/configuration-file-reference/10.4.1-configuration-file-reference/ (`app.conf`, `props.conf`) |
| sourcetypes | https://help.splunk.com/en/supported-add-ons/about-the-splunk-supported-add-ons (source types for add-ons) |
| pipeline | https://help.splunk.com/en/data-management/splunk-enterprise-admin-manual/10.4/administer-splunk-enterprise-with-configuration-files/configuration-parameters-and-the-data-pipeline |
| addon-install | https://help.splunk.com/en/supported-add-ons/about-the-splunk-supported-add-ons/installing-splunk-add-ons |
| index-vs-search | Managing Indexers and Clusters of Indexers, "Index time versus search time" (help.splunk.com) |
| cim-normalize | https://help.splunk.com/en/data-management/common-information-model/8.6/using-the-common-information-model/use-the-cim-to-normalize-data-at-search-time |
| sequence | https://help.splunk.com/en/splunk-enterprise/manage-knowledge-objects/knowledge-management-manual/10.4/get-started-with-knowledge-objects/the-sequence-of-search-time-operations |
| gold | https://dev.splunk.com/enterprise/docs/planapps/splunk-add-on-gold-standard/add-on-pillars |
| gold-assess | https://dev.splunk.com/enterprise/docs/planapps/splunk-add-on-gold-standard/add-on-self-assessment |
| cloud-private-apps | https://help.splunk.com/en/splunk-cloud-platform/administer/admin-manual/10.5.2605/manage-apps-and-add-ons-in-splunk-cloud-platform/manage-private-apps-on-your-splunk-cloud-platform-deployment |
| cloudready | https://dev.splunk.com/enterprise/docs/planapps/cloudready |
| splunkbase-std | https://dev.splunk.com/enterprise/docs/releaseapps/splunkbase/approvalcriteria |
| slim-cli | https://dev.splunk.com/enterprise/reference/packagingtoolkit/packagingtoolkitcli |
| ptsa | https://splunk.github.io/pytest-splunk-addon/ |
| ai-catalog | https://dev.splunk.com/enterprise/reference/appinspect/appinspectcheck |

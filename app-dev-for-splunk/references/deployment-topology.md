# Deployment topology: where each part of an app runs

Load this when deciding how to split an app, when an app must work in a distributed or clustered deployment, or when planning an upgrade. An app that works on a single instance can still duplicate data, lose settings or fail to install once it meets a search head cluster or Splunk Cloud.

## Contents
1. Tiers and what runs where
2. Splitting a solution
3. Search head clusters
4. Indexer clusters and the deployment server
5. Splunk Cloud: Classic and Victoria
6. Upgrade semantics
7. Design checklist
8. Sources

## 1. Tiers and what runs where

Each phase processes a piece of data exactly once. A setting therefore belongs on one component only: the first one in the deployment that performs that phase. [src: pipeline]

| Content | Universal forwarder | Heavy forwarder | Indexer | Search head |
|---|---|---|---|---|
| `inputs.conf`, modular and scripted inputs | yes (no Python on a UF: scripts must not need it) | yes, the usual collection tier | rarely | only in special cases; never configure inputs on a cluster |
| Input-phase props: `CHARSET`, `NO_BINARY_CHECK`, `CHECK_METHOD`, `sourcetype` assignment | yes | yes | if it reads the data itself | no |
| `EVENT_BREAKER_ENABLE`, `EVENT_BREAKER` | yes (this is where they apply) | no | no | no |
| `INDEXED_EXTRACTIONS` (structured parsing) | yes | yes | if first | no |
| Parsing props: `LINE_BREAKER`, `SHOULD_LINEMERGE`, `TRUNCATE`, `TIME_PREFIX`, `TIME_FORMAT`, `TZ`, `TRANSFORMS-`, `SEDCMD-`, and the transforms they name | no | yes, when the data passes through one | yes, when no heavy forwarder is in the path | no |
| `indexes.conf` | no | no | yes | no (single instance: yes) |
| Search-time props: `EXTRACT-`, `REPORT-`, `KV_MODE`, `FIELDALIAS-`, `EVAL-`, `LOOKUP-`; eventtypes, tags, macros, saved searches, data models, lookups, views | no | no | no | yes |
| Custom search commands | no | no | yes, for distributable streaming commands (sent in the knowledge bundle) | yes |
| REST endpoints, alert actions, setup pages, KV Store | no | no | no | yes |

[src: pipeline] [src: addon-install] [src: deploy-arch]

- **INFO** Parsing happens once, on the first full Splunk instance that sees the data: where heavy forwarders send data on to the indexers, the parsing settings go on the heavy forwarders. Settings on the indexer are then ignored for that data. [src: pipeline]
- **INFO** Splunk's guidance for add-ons: when in doubt install on every tier and enable inputs only where needed; for add-ons that Splunk supports, the guidance calls installing on all tiers safe. That works only if the app is built so that installing it everywhere is harmless: inputs disabled, searches not scheduled, nothing that starts by itself. [src: addon-install]

## 2. Splitting a solution

- **SHOULD** Separate data collection and parsing from search-time content when they go to different tiers: an add-on (inputs, index-time props and transforms, sourcetypes, CIM mapping) and an app (dashboards, saved searches, macros, data models, lookups). The add-on goes wherever the data is collected and parsed and also to search heads for its search-time knowledge; the app goes to search heads only. This follows from the tier table; it is a convention, not a platform rule.
- **INFO** Enterprise Security imports knowledge objects only from apps whose id starts with `TA-`, `SA-` or `DA-ESS-`; the `Splunk_TA_`, `Splunk_SA_` and `Splunk_DA-ESS_` prefixes are reserved for Splunk. [src: cloudready]
- **INFO** The Packaging Toolkit can cut one source tree into per-tier packages (`slim partition`), guided by `targetWorkloads` in `app.manifest` and `@placement` annotations in spec files. Administrators can also repackage an app themselves. [src: deploy-arch] [src: slim-cli]
- **SHOULD** State in the README and on Splunkbase which tier each package belongs on. Splunk names this as a best practice for public apps: say where the app is to be deployed. [src: custominputs]

## 3. Search head clusters

- **MUST** Apps reach a cluster through the deployer (`$SPLUNK_HOME/etc/shcluster/apps/<app>` then `splunk apply shcluster-bundle`), never through the deployment server and never by copying files to members. The bundle must always contain every app previously pushed: an app removed from the bundle is removed from the members. [src: shc-deployer] [src: app-deploy]
- **INFO** `deployer_push_mode` in `app.conf [shclustering]` decides what a push does to members. It is the administrator's setting; know the default because it shapes what your app may rely on. [src: shc-deployer] [src: app-conf-spec]

| Mode | Pushes | Effect on members |
|---|---|---|
| `merge_to_default` (default for all but built-in apps) | `local/` merged into `default/` on the deployer, then `default/` only; `local.meta` merged into `default.meta` | Members' `default/` is replaced; nothing lands in their `local/`, so run-time changes survive |
| `full` | `default/`, `local/`, user directories | `default/` replaced; local and user content merged, the member's existing values win. Pushes any unencrypted secret sitting in `default/` |
| `default_only` | everything except `local/` and user directories | `default/` replaced, `local/` untouched |
| `local_only` (default for built-in apps) | `local/` and metadata | Only for apps that already exist on members |

`deployer_lookups_push_mode`: `always_preserve` (default: members' lookup files are kept), `always_overwrite`, `overwrite_on_change`, `preserve_lookups` (honours the `-preserve-lookups` flag of the push command).

- **INFO** What replicates between members at run time: changes to knowledge objects (saved searches, lookups, dashboards, and the conf types on the replication list) made in Splunk Web, with the Splunk CLI or over the REST API. Changes made by hand, such as editing a configuration file directly, are not replicated by the cluster. Credentials stored through `storage/passwords` and KV Store data replicate too. [src: sh-replication] [src: secret-deploy] [src: kvstore-admin]
- **MUST** Consequences for app code:
  - Never write into `default/`: the next push replaces it.
  - Never write files under the app directory to persist anything: the file exists on one member only. Persist through REST: conf endpoints, KV Store, `storage/passwords`. [src: csc-security]
  - Custom conf files replicate only when the app ships `conf_replication_include.<name> = true` in `default/server.conf` (`check_custom_conf_replication`). [src: cloudready]
  - Custom conf files need `[triggers] reload.<name> = simple`, or each change asks every member to restart.
- **MUST** Do not collect data on a cluster: on a search head cluster an add-on is supported for its search-time functions and not for data collection, and inputs configured there run more than once. There is no supported setting that restricts an input to one member (`run_only_one` is "Currently not supported"). [src: addon-install] [src: inputs-conf-spec]
- **INFO** A push can trigger a rolling restart of the members. An app that forces restarts (missing reload triggers, `state_change_requires_restart`) makes every change expensive. [src: shc-deployer]

## 4. Indexer clusters and the deployment server

- **INFO** Peers receive apps from the cluster manager: `$SPLUNK_HOME/etc/manager-apps/<app>` (the old name `master-apps` is deprecated), then a bundle push. The manager distributes the whole bundle, and it replaces everything in the bundle the peers received before. Only index-time content belongs there: `indexes.conf`, parsing `props.conf` and `transforms.conf`. [src: idx-cluster]
- **INFO** The deployment server manages forwarders (and can feed the cluster manager and the deployer), not cluster members directly. It hands each client its apps and may restart the client afterwards. [src: app-deploy] [src: ds-updates]
- **MUST** A configured polling input deployed to several forwarders collects the same data several times: Splunk's guidance warns that pushing a configured add-on from a deployment server to several collecting forwarders duplicates the data. Ship unconfigured, enable on one. [src: addon-install]
- **MUST** An app never ships `deploymentclient.conf`, `serverclass.conf`, `outputs.conf` or `limits.conf`: those belong to the administrator, and Cloud vetting rejects them. [src: cloudready]

## 5. Splunk Cloud: Classic and Victoria

A stack has one of two Experiences; Splunk assigns it and the customer cannot change it (Splunk Web > Support & Services > About shows which). [src: cloud-experience]

| | Victoria | Classic |
|---|---|---|
| Private app install | Self-service: Apps > Install app from file, or the ACS API | Self-service upload for search heads; apps that need the IDM or a premium search head go through Splunk Support |
| Where the app lands | Every search head and cluster member, including premium ones; indexing-related files (`indexes.conf`, `props.conf`, `transforms.conf`) also on indexers | Regular search heads and indexers |
| Modular and scripted inputs | Run on the search heads | Run on the Inputs Data Manager; `inputs.conf` is not distributed to search heads |
| Targeted install on one search head | Available on newer versions (admin manual, Cloud 10.2.2510 and later) | No |

[src: cloud-private-apps] [src: custominputs] [src: deploy-arch] [src: cloud-targeted]

- **MUST** Build for both. Splunk expects every app to work on both architectures and to avoid configuration conflicts under the rules of file precedence. Code that was isolated on an IDM shares a search head with everything else on Victoria. [src: cloud-private]
- **MUST** Because a Victoria install lands on every search head, anything that runs by itself runs everywhere: scheduled searches, lookup-populating searches, summary indexing, data model acceleration, inputs. Ship them disabled and document which one search head should enable them. [src: cloud-private-apps]
- **MUST** The install gate is AppInspect: 0 failures, 0 errors, 0 manual checks, package at most 128 MB, no static dependencies. A downgrade means uninstalling and uploading the older version. Details and commands: [packaging-and-release.md](packaging-and-release.md), rules: [cloud-requirements.md](cloud-requirements.md). [src: cloud-private-apps]
- **INFO** An upgrade on Cloud never replaces an existing lookup file: Victoria keeps the installed file and only adds new ones. Ship changed seed data under a new file name, or populate lookups with a search. [src: cloud-private-apps]
- **INFO** Outbound connections from Cloud use HTTPS on 443; other destinations or ports need an outbound rule that the customer creates through ACS. Tell them which host and port the app needs. [src: cloudready] [src: cloud-outbound]

## 6. Upgrade semantics

- **INFO** An upgrade replaces `default/` and keeps `local/`. Administrator and user changes therefore survive only because they live in `local/`. [src: anatomy]
- **MUST** Change both `[launcher] version` (with `[id] version`) and `[install] build` in every release. Cloud rejects an upload whose version and build are unchanged as already installed, and browsers keep cached JS and CSS until `build` changes. [src: cloud-private] [src: app-conf-spec]
- **MUST** Keep names stable across versions: app id, conf file names, stanza names, sourcetypes, KV Store collection names, credential realm and name, saved search names, capability and role names. Renaming any of them strands the user's `local/` overrides, stored credentials, KV Store data, scheduled searches or role assignments. When a rename is unavoidable, ship a documented migration and keep reading the old name for a release.
- **MUST** Settings removed from `default/` may still exist in users' `local/`: the code must tolerate old keys and old values.
- **SHOULD** Test the upgrade, not only the fresh install: install the previous release, configure it, create local overrides, then install the new package and confirm settings, credentials, checkpoints and schedules are intact. Splunk's Gold Standard lists upgrade testing and a migration guide as part of a quality add-on. [src: gold]
- **INFO** What happens to shipped lookup files on a plain Enterprise upgrade (overwritten or kept) was not found in the documentation; test it for the app if it matters.

## 7. Design checklist

- Every component is assigned to a tier, and the README says which package goes where.
- Installing the app on any tier is harmless: inputs and scheduled searches ship disabled, nothing starts by itself.
- No run-time writes to the app directory; state is in KV Store, credentials in `storage/passwords`, settings in a conf file written through REST.
- Every custom conf file has a reload trigger, cluster replication and a spec file.
- Index-time and search-time settings for a sourcetype are complete on their own tier ([data-onboarding.md](data-onboarding.md)).
- Works on Victoria and Classic; nothing depends on the IDM or on a single search head.
- Upgrade from the previous release tested; names unchanged; version and build both changed.

## 8. Sources

| Tag | Source |
|---|---|
| pipeline | https://help.splunk.com/en/data-management/splunk-enterprise-admin-manual/10.4/administer-splunk-enterprise-with-configuration-files/configuration-parameters-and-the-data-pipeline |
| addon-install | https://help.splunk.com/en/supported-add-ons/about-the-splunk-supported-add-ons/installing-splunk-add-ons |
| deploy-arch | https://dev.splunk.com/enterprise/docs/releaseapps/deploymentarchitecture |
| custominputs | https://dev.splunk.com/enterprise/docs/developapps/manageknowledge/custominputs |
| slim-cli | https://dev.splunk.com/enterprise/reference/packagingtoolkit/packagingtoolkitcli |
| shc-deployer | https://help.splunk.com/en/splunk-enterprise/administer/distributed-search/10.4/update-search-head-cluster-members/use-the-deployer-to-distribute-apps-and-configuration-updates |
| sh-replication | https://help.splunk.com/en/splunk-enterprise/administer/distributed-search/10.4/update-search-head-cluster-members/configuration-updates-that-the-cluster-replicates |
| app-deploy | https://help.splunk.com/en/splunk-enterprise/administer/admin-manual/10.4/meet-splunk-apps/app-deployment-overview |
| idx-cluster | https://help.splunk.com/en/splunk-enterprise/administer/manage-indexers-and-indexer-clusters/10.4/configure-the-peers/update-common-peer-configurations-and-apps |
| ds-updates | Updating Splunk Enterprise Instances, "How deployment updates happen" (help.splunk.com, 9.0 copy) |
| app-conf-spec, inputs-conf-spec | https://help.splunk.com/en/splunk-enterprise/administer/admin-manual/10.4/configuration-file-reference/10.4.1-configuration-file-reference/ (`app.conf`, `inputs.conf`) |
| anatomy | https://dev.splunk.com/enterprise/docs/developapps/createapps/appanatomy |
| cloud-private | https://dev.splunk.com/enterprise/docs/releaseapps/manageprivatecloud |
| cloud-private-apps | https://help.splunk.com/en/splunk-cloud-platform/administer/admin-manual/10.5.2605/manage-apps-and-add-ons-in-splunk-cloud-platform/manage-private-apps-on-your-splunk-cloud-platform-deployment |
| cloud-targeted | https://help.splunk.com/en/splunk-cloud-platform/administer/admin-manual/10.5.2605/manage-apps-and-add-ons-in-splunk-cloud-platform/targeted-app-installation-on-victoria-experience |
| cloud-experience | Splunk Cloud Platform Admin Manual, "Determine your Splunk Cloud Platform Experience" (help.splunk.com) |
| cloud-outbound | Admin Config Service manual, "Configure outbound ports" (help.splunk.com) |
| cloudready | https://dev.splunk.com/enterprise/docs/planapps/cloudready |
| csc-security | https://dev.splunk.com/enterprise/docs/devtools/customsearchcommands/securityresponsibilities |
| secret-deploy | Securing Splunk Enterprise, "Deploy secure passwords across multiple servers" (help.splunk.com) |
| kvstore-admin | Admin Manual, "About the app key value store" (help.splunk.com) |
| gold | https://dev.splunk.com/enterprise/docs/planapps/splunk-add-on-gold-standard/add-on-pillars |

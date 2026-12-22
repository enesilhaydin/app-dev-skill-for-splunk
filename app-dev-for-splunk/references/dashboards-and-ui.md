# Dashboards and UI in Splunk apps

Use this file when an app ships views, navigation, dashboards, custom JS/CSS, custom visualizations or a React page. Targets Splunk Enterprise 10.4 docs; Cloud-specific rules are summarised here and owned by `cloud-requirements.md`.

## Contents
1. Where views and navigation live
2. Choosing a UI technology
3. Simple XML essentials
4. Tokens, filters, drilldown
5. Base and post-process searches
6. Dashboard Studio storage format
7. Custom JavaScript and CSS
8. Prohibited UI patterns
9. Custom visualizations
10. Splunk UI Toolkit (React) in brief
11. Static asset caching and `[install] build`
12. Dashboard performance
13. Silent failures and gotchas
14. Verify
15. Sources

## 1. Where views and navigation live

| Item | Path in the app | Notes |
|---|---|---|
| Simple XML or Studio dashboard | `default/data/ui/views/<name>.xml` | Edits made in Splunk Web land in `local/data/ui/views/`; never ship `local/` [src: anatomy] |
| Navigation | `default/data/ui/nav/default.xml` | The only file allowed in `default/data/ui/nav/` [src: cloudready] |
| Permissions | `metadata/default.meta` | Never ship `metadata/local.meta` (`check_for_local_meta`) [src: anatomy, appinspect] |
| Static JS/CSS/images | `appserver/static/` | Not created by the barebones template; create it [src: modifydash] |

- **MUST** Put dashboards in `default/`, not `local/`. `local/` is excluded from packages (Cloud vetting fails on it) and `default/` is what upgrades replace [src: anatomy, cloudready].
- **MUST** `default/data/ui` may contain only `.html` and `.xml` files (`check_default_data_ui_file_allow_list`) [src: cloudready, appinspect].
- **INFO** Dashboard view names are file names without `.xml`. The nav bar shows the `<label>` inside the dashboard XML, not a label on the nav `<view>` element (community statement, unverified).

### Navigation XML (`default.xml`)

```xml
<nav search_view="search" color="#0072C6">
  <view name="acme_widget_overview" default="true" />
  <collection label="Dashboards">
    <view name="acme_widget_health" />
    <view source="unclassified" />
  </collection>
  <collection label="Reports">
    <saved name="acme_widget_report_errors" view="acme_widget_overview" />
  </collection>
  <a href="https://example.com/docs" target="_blank">Documentation</a>
</nav>
```

| Element | Attributes | Meaning |
|---|---|---|
| `nav` | `search_view` (default `search`), `color` (hex; only visible behind a transparent icon) | Root [src: nav-ref] |
| `view` | `name`, `default` (`true`/`false`), `source` (`all` or `unclassified`), `match` (substring) | Dashboard link or dynamic list |
| `saved` | `name`, `view`, `source`, `match` | Report link; `view` picks the dashboard that renders it |
| `collection` | `label` | Menu; collections can be nested two levels deep |
| `a` | `href`, `target` | External link |

- **MUST** Mark exactly one `<view default="true">` to control the app home. Rule from the docs: without a view marked as default, whichever view `default.xml` lists first is used. [src: nav-howto]
- **SHOULD** List views explicitly. `source="all"` also lists every dashboard other apps export to you, and the report list is capped at 500 by default (`appNavReportsLimit` in `web.conf` raises it) [src: nav-howto].
- **SHOULD** Link only to views the app ships, plus the ones the Search app shares with every app (`search`, `reports`, `alerts`, `dashboards`, `datasets`). An entry for a view that belongs to an optional app is empty wherever that app is not installed; `lint_app.py` reports such entries as UI013.
- **INFO** Modern (Cisco Splunk) navigation needs `react-page` 8.3.x and `[feature:modern-nav]` set to `TRUE` in `web-features.conf`; classic `default.xml` still applies to classic nav [src: nav-howto].
- **INFO** Apply changes without restart: open `http://<host>:<mport>/debug/refresh` and click Refresh [src: nav-howto, assetcaching].

## 2. Choosing a UI technology

| Need | Use | Why |
|---|---|---|
| Standard dashboards, inputs, drilldown, no custom code | Dashboard Studio (`<dashboard version="2">`) | Absolute and grid layouts, shapes, images, defaults; PDF/PNG export [src: studio-compare] |
| Custom JS or CSS on a dashboard | Simple XML (`version="1.1"`) | Classic supports custom JavaScript (JS), Studio does not; same for CSS [src: studio-compare] |
| Radio, checkbox or link-list inputs | Simple XML | Studio does not support radio, checkbox or link list inputs [src: studio-compare] |
| `<condition>`/`unset` token logic, if/then token logic | Simple XML | Studio tokens are "Yes; limited" [src: studio-compare] |
| New chart type | Custom visualization, newer framework (section 9) | Legacy API triggers an AppInspect warning |
| Full application UI (multi-page, forms, KV store editor) | Splunk UI Toolkit React app (section 10) | SplunkJS stack is frozen [src: webframework] |
| Anything that needs an iframe, Mako template or CherryPy controller | Do not build it (section 8) | Cloud vetting rejects it |

- **MUST** Do not create new HTML dashboards (`default/data/ui/html/`). They are deprecated and fail `check_html_dashboards` [src: lantern-html, appinspect].
- **SHOULD** Prefer Studio for new read-only dashboards. Use Simple XML only for the gaps in the table. Do not mix: a dashboard is one format.
- **INFO** Studio vs Simple XML feature table is documented as changing from one Splunk Dashboard Studio release to the next; re-check the page for the target version [src: studio-compare].

## 3. Simple XML essentials

```xml
<form version="1.1" theme="light">
  <label>Acme Widget Overview</label>
  <description>Widget events by status.</description>
  <fieldset submitButton="false" autoRun="true">
    <input type="time" token="tr">
      <label>Time range</label>
      <default><earliest>-24h@h</earliest><latest>now</latest></default>
    </input>
    <input type="dropdown" token="status_tok">
      <label>Status</label>
      <choice value="*">All</choice>
      <default>*</default>
      <search>
        <query>| tstats count where `acme_widget_index` by acme_widget_status</query>
        <earliest>-7d@d</earliest><latest>now</latest>
      </search>
      <fieldForLabel>acme_widget_status</fieldForLabel>
      <fieldForValue>acme_widget_status</fieldForValue>
    </input>
  </fieldset>
  <row><panel>
    <title>Events by status</title>
    <chart>
      <search>
        <query>`acme_widget_index` status=$status_tok|s$ | timechart count by status</query>
        <earliest>$tr.earliest$</earliest><latest>$tr.latest$</latest>
      </search>
      <option name="drilldown">none</option>
    </chart>
  </panel></row>
</form>
```

- **MUST** Declare `version="1.1"` on every `<dashboard>` and `<form>` root (`check_simplexml_standards_version`). It certifies jQuery 3.5+ (only jQuery 3.5 and higher are part of version 1.1, and no other version is to be specified) [src: simplexml-ref, jquery].
- **MUST** Do not use removed elements: `<list>`, `<populatingSearch>`, `<populatingSavedSearch>`, `<earliestTime>`, `<latestTime>`, `<option name="previewResults">`; AppInspect has a check for each. Use `<search>`, `<earliest>`, `<latest>` [src: appinspect].
- **SHOULD** Avoid `<option name="refresh.auto.interval">` in shipped XML: the 10.4 reference still lists it, but AppInspect flags it as deprecated (conflict; run AppInspect to confirm) [src: simplexml-ref, appinspect].
- **INFO** Root hierarchy: `<init>`, `<label>`, `<description>`, `<search>` (global base), then `<row>`/`<panel>`. A `<form>` additionally has one `<fieldset>` with `<input>` children [src: simplexml-ref].
- **INFO** Root attributes: `hideChrome`, `hideAppBar`, `hideEdit`, `hideExport`, `hideFilters` (form only), `hideSplunkBar`, `hideTitle`, `isVisible` (false hides it from lists and menus), `onunloadCancelJobs`, `refresh` (seconds), `script`, `stylesheet`, `theme`, `version` [src: simplexml-ref].
- **SHOULD** Set `onunloadCancelJobs="true"` on search-heavy dashboards so abandoned page loads stop consuming search slots (attribute documented; effect on load is an inference) [src: simplexml-ref].
- **MUST** Search ids: letters, digits, underscore; at least two characters; not starting with a digit or underscore; never `dashboard`, `default`, `footer`, `header`, `search`, `submitted`, `url` [src: simplexml-ref].
- **SHOULD** Use `depends`/`rejects` (comma-separated token lists) on panels, rows, visualizations and searches to show or hide content. If a `<search depends=...>` does not dispatch, its panel does not render [src: simplexml-ref].
- **SHOULD** Do not use real-time searches to populate inputs: a change in the search results does not update the input choices. [src: simplexml-ref, simplexml-searches]
- **SHOULD** Use the app's index macro (`acme_widget_index`, see `knowledge-objects.md`) instead of hard-coded `index=` so admins can point the dashboard at their index.

## 4. Tokens, filters, drilldown

Token use in a search: `$token_name$`. Set tokens with `<set token="...">`, `<unset>`, `<eval token="...">`, `<init>`, input `<change>` handlers and drilldown `<condition>` [src: simplexml-searches, simplexml-tokens].

| Filter | Effect | Default for | Use when |
|---|---|---|---|
| `$tok\|s$` | Wraps in double quotes, escapes inner `"` | none | The value goes into SPL as a string: `sourcetype=$st\|s$` |
| `$tok\|h$` | HTML-escapes | `<html>` element | Rendering token text inside `<html>` panels |
| `$tok\|u$` | URL-encodes | `<link>` element | Building drilldown URLs by hand |
| `$tok\|n$` | Turns the default filter off, no escaping | none | You deliberately inject raw SPL fragments (inputs with `prefix`/`suffix`, `$tok\|n$` in `<link>`) |

[src: simplexml-tokens]

- **MUST** Quote user-controlled tokens that land in SPL with `|s`. Unquoted tokens let a value alter the search (SPL injection). Rules and examples belong to `security.md`.
- **MUST** Use `|n` only on tokens your own code set (static `<choice value>` or `<eval>` output), never on free-text input. `|n` removes the default escaping on `<link>` and `<html>` [src: simplexml-tokens].
- **INFO** Predefined drilldown tokens include `$click.value$`, `$click.value2$`, `$click.name$`, `$row.<field>$`; time tokens come from time inputs as `$tr.earliest$` and `$tr.latest$` [src: simplexml-tokens].
- **INFO** Drilldown is off for new content. Saving a visualization adds `<option name="drilldown">none</option>`; "do not delete this `<option>`" or the drilldown editor desynchronises. `<link target="blank">` opens a new tab; the default in Simple XML is the same tab [src: drilldown].

```xml
<table>
  <search><query>`acme_widget_index` | stats count by status</query>
    <earliest>$tr.earliest$</earliest><latest>$tr.latest$</latest></search>
  <option name="drilldown">cell</option>
  <drilldown>
    <condition field="status">
      <set token="status_tok">$click.value2$</set>
    </condition>
    <condition field="count">
      <link target="_blank">/app/acme_widget/acme_widget_detail?form.status=$row.status|u$</link>
    </condition>
  </drilldown>
</table>
```

(`<condition field=...>` pattern and `<set>` form are from the docs [src: simplexml-tokens]; the `|u` use in a link is the documented default for `<link>`.)

## 5. Base and post-process searches

```xml
<search id="acme_widget_base">
  <query>`acme_widget_index` | stats count by status, host</query>
  <earliest>$tr.earliest$</earliest><latest>$tr.latest$</latest>
</search>
...
<chart><search base="acme_widget_base"><query>| stats sum(count) by status</query></search></chart>
```

- **MUST** Make the base search transforming (`stats`, `chart`, `timechart`). A non-transforming base keeps only the first 500,000 events (`max_count`) and "silently" ignores the rest [src: simplexml-searches].
- **MUST** Put `<earliest>`/`<latest>` on the base. Post-process searches ignore their own time modifiers [src: simplexml-ref].
- **MUST** If a base must be non-transforming, list needed fields with `| fields`. Do not reference fields the base does not output [src: simplexml-searches].
- **MUST** Do not use `collect` in a base used for post-processing [src: simplexml-searches].
- **SHOULD** Use few base searches (several are often less efficient than a single one) and keep post-process steps light; heavy post-processing can hit the 30 s Splunk Web client timeout [src: simplexml-searches].
- **INFO** Chained post-process searches are supported in Simple XML; a leading pipe is added automatically unless you start with one, which matters for comments [src: simplexml-searches].
- **INFO** Saved searches in a dashboard run only up to the concurrency limit. For many panels, call the saved search from an inline search with `| savedsearch` [src: simplexml-searches].
- **INFO** Studio equivalent: `ds.search` base plus `ds.chain` with `"extend": "<ds key>"`. Only two chain levels; chains cannot set `queryParameters`, `refresh` or `refreshType` [src: studio-chain].

## 6. Dashboard Studio storage format

```xml
<dashboard version="2" theme="light">
  <label>Acme Widget Health</label>
  <description>Ingest health for Acme Widget.</description>
  <definition><![CDATA[
{
  "title": "Acme Widget Health",
  "description": "",
  "inputs": {
    "input_global_trp": {
      "type": "input.timerange",
      "title": "Time range",
      "options": { "defaultValue": "-24h@h,now", "token": "global_time" }
    }
  },
  "defaults": {
    "dataSources": { "ds.search": { "options": { "queryParameters": {
      "earliest": "$global_time.earliest$", "latest": "$global_time.latest$" } } } }
  },
  "dataSources": {
    "ds_events": { "type": "ds.search", "name": "Events",
      "options": { "query": "`acme_widget_index` | stats count" } }
  },
  "visualizations": {
    "viz_count": { "type": "splunk.singlevalue", "dataSources": { "primary": "ds_events" }, "options": {} }
  },
  "layout": {
    "globalInputs": [ "input_global_trp" ],
    "layoutDefinitions": { "layout_1": { "type": "absolute", "options": { "width": 1440, "height": 960 },
      "structure": [ { "item": "viz_count", "type": "block", "position": { "x": 0, "y": 0, "w": 300, "h": 200 } } ] } },
    "tabs": { "items": [ { "layoutId": "layout_1", "label": "Overview" } ] }
  }
}
  ]]></definition>
  <meta type="hiddenElements"><![CDATA[ { "hideEdit": false, "hideOpenInSearch": false, "hideExport": false } ]]></meta>
</dashboard>
```

(Structure copied from the official REST example, trimmed [src: studio-rest].)

- **MUST** Root is `<dashboard version="2">` (optional `theme="light|dark"`); the JSON sits inside `<definition>` wrapped in `<![CDATA[ ... ]]>`; `<meta type="hiddenElements">` is also CDATA JSON and affects view mode only [src: studio-rest].
- **INFO** The file lives at `default/data/ui/views/<name>.xml`. The REST endpoint `servicesNS/<user>/<app>/data/ui/views` takes this XML as `eai:data`; the on-disk path itself is stated by the upstream converter skill, not by the REST page (unverified on official docs) [src: studio-rest, converter-upstream].
- **INFO** Upstream converter templates also include `<assets><![CDATA[{}]]></assets>` after `<definition>` (not on the official page) [src: converter-upstream].
- **INFO** JSON top-level sections: `title`, `description`, `inputs`, `defaults`, `visualizations`, `dataSources`, `expressions`, `layout`, `applicationProperties` (for example `{"hideExport": true, "hideViewModeActionMenu": true}`) [src: studio-def].
- **SHOULD** Validate the JSON before saving; the source editor validates little, and every viz `dataSources.primary`, `ds.chain` `extend`, and `layout.globalInputs` entry must resolve to an existing key [src: studio-def, converter-upstream]. `scripts/lint_app.py` reports the dangling ones as UI012: a visualization or input that uses an undefined data source, a chain that extends a missing data source or itself, a `ds.savedSearch` without `options.ref`, a `globalInputs` entry or a tab layout that does not exist, and a layout item that is neither a visualization nor an input. The result of each is an empty panel without an error.
- **SHOULD** Grid layouts: each row must sum to exactly 1440 px with no gaps or the panel shows "Viz panel incorrectly configured" [src: converter-upstream].
- **INFO** Data source `refresh` is a time string (`"5s"`, `"1m"`); `refreshType` is `delay` (default, counts down after completion) or `interval` (counts down from dispatch) [src: studio-resources, studio-datasource].

Traps in a Studio definition. These come from Splunk's `splunk-dashboard-converter` skill and were not confirmed here on an instance; `scripts/lint_app.py` reports the first four as UI012 [src: converter-upstream]:
- **MUST** Every `$eval:<name>$` and `$condition:<name>$` resolves to an entry in `expressions`, and `showConditions` / `hideConditions` list the key of the condition object, not its `name`.
- **MUST** Expressions are JSONata, not SPL eval: equality is `=` (`==` is a syntax error), strings are joined with `&`, and a token is tested with `$isSet($tok$)` so the expression is re-evaluated when the token changes.
- **MUST** A dropdown or radio `items` entry whose `value` is the empty string is dropped silently; use a sentinel such as `"none"` and handle it in the search.
- **MUST** Data source keys and names use letters, digits, spaces, `-`, `_` and `.` only.
- **SHOULD** Every input property sits inside `options` (including `token`); a time input's `defaultValue` is one string such as `"-24h@h,now"`; a dropdown filled by a search needs an `encoding` block; `layout.globalInputs` lists exactly the keys of `inputs`.
- **INFO** `input.multiselect` ignores `delimiter`, `prefix` and `suffix` (values are joined with commas); on text and dropdown inputs prefix and suffix are applied again on a hard reload, which yields `index=index=...`. Put the field name into the search, not into the input.
- **INFO** A token such as `$<name>:result.<field>$` refers to the data source's `name`, not its key, and needs `enableSmartSources: true` on that data source.
- **INFO** Drilldowns are `eventHandlers` of type `drilldown.setToken`, `drilldown.unsetTokens`, `linkToDashboard` (tokens passed as `form.<token>`), `linkToSearch` or `customUrl`. A `customUrl` built from a token needs the same care as a link in Simple XML (section 4).
- **INFO** `fieldColors` has no effect on `splunk.pie` and `splunk.column` (use `seriesColors`, a JSON array of strings); the grid background colour belongs in `layoutDefinitions.<layout>.options`.
- **INFO** Two forms of a default time range circulate: `defaults.dataSources["ds.search"].options.queryParameters` (shown above) and `defaults.dataSources.global.options.queryParameters`. Keep the one the installed Studio writes when a dashboard is saved from the UI.
- **INFO** Studio dashboards ship no custom JS or CSS. A custom visualization is the supported extension (section 9).

## 7. Custom JavaScript and CSS (Simple XML only)

```xml
<dashboard version="1.1" script="acme_widget_dash.js" stylesheet="acme_widget_dash.css">
```

```javascript
require([
  "splunkjs/mvc",
  "splunkjs/mvc/simplexml/ready!"
], function (mvc) {
  var tokens = mvc.Components.get("submitted");
  // read or set tokens, attach to components by id
});
```

- **MUST** Files live in `appserver/static/` (any subfolder). Reference another app's file as `script="otherapp:file.js"` [src: simplexml-ref, modifydash].
- **MUST** Load SplunkJS through `"splunkjs/mvc/simplexml/ready!"`. Page text: it takes care of loading the components and dependencies that are needed, returns no value, so it can be the last array entry with no function argument [src: modifydash]. Code that touches panels before the gate runs finds no components. Community answers say `splunkjs/ready!` loads only the library and the Simple XML gate waits for dashboard elements (unverified, not on an official page).
- **MUST** Make all custom JS compatible with jQuery 3.5+ and keep `version="1.1"`; bundle jQuery 3.5 or newer if you bundle it (the docs say to make sure `jQuery 3.5` is what the app specifies) [src: jquery]. Test by temporarily removing the `version` attribute on a 8.2+ instance [src: jquery].
- **MUST** Reference only files inside your app. Never import Splunk Web's own files by path (section 8).
- **SHOULD** Treat SplunkJS as frozen: active development of new features for the SplunkJS stack component has ended at Splunk, and no further guidance is being added. Dashboards that link dynamically to Splunk's JS/CSS may stop working after an upgrade; keep scripts small and defensive [src: webframework, modifydash].
- **SHOULD** Escape any search value or token before putting it into the DOM (use `.text()`, not `.html()`). Detail in `security.md`.

## 8. Prohibited UI patterns

| Pattern | AppInspect check | Cloud | Fix |
|---|---|---|---|
| Importing Splunk Web files directly from the search head by path (hotlinking) | `check_hotlinking_splunk_web_libraries` | fails | Use `splunkjs/*` modules via the loader or bundle your own copy [src: jquery, appinspect, cloudready] |
| Iframes | Cloud-ready rule: inline frames are forbidden in Splunk Web apps | fails | Use a custom visualization (sandboxed by the platform) or link out [src: cloudready] |
| HTML dashboards | `check_html_dashboards` | fails | Rebuild in Studio or Simple XML [src: lantern-html] |
| Custom Mako templates under `appserver/templates/` or `appserver/modules/` | `check_for_custom_mako_templates` | fails | Use dashboards or a React page [src: appinspect] |
| Custom CherryPy controllers in `web.conf` | `check_cherrypy_controllers` | fails | Use a REST handler, see `rest-endpoints.md` [src: appinspect] |
| `default/viewstates.conf` | `check_for_viewstates_conf` | fails | Remove [src: appinspect] |
| Removed SplunkJS imports (`d3chartview`, `googlemapsview`, `splunkjs/mvc/headerview`, `footerview`) | `check_for_splunk_js_*` | fails | Use current views [src: appinspect] |
| Telemetry collection from Splunk Web code | Cloud-ready rule | fails | Remove [src: cloudready] |

Security reasoning (XSS, token injection, CSP) lives in `security.md`; test tooling in `security-testing.md`.

## 9. Custom visualizations

- **MUST** Use the newer Dashboard Studio extension framework for new visualizations. `check_for_legacy_custom_visualizations` warns when `visualizations.conf` omits `framework_type` or sets `framework_type = legacy_visualization` [src: appinspect].
- **INFO** Generated project (upstream skill): `visualizations/<viz>/config.json`, `visualizations/<viz>/src/visualization.js(x)`; the packager writes `default/visualizations.conf` with `framework_type = studio_visualization` and `metadata/default.meta`; the built file installs at `appserver/static/visualizations/<viz>/visualization.js`; the dashboard JSON type string is `<app-id>.<viz-name>`. Requires Splunk Enterprise 10.4+ (or the equivalent Cloud release), Node 22+, Yarn 1.22+. Scaffold with `npx @splunk/create@latest --mode=dashboard-studio-extension <app_id>` [src: customviz-upstream, npm-create].
- **MUST** `config.json` per viz defines name, `dataContract` (`requiredDataSources`, `optionalDataSources`), `optionsSchema`, `editorConfig`; set `showDrilldown`/`canSetTokens` only when needed. A restart is needed after turning on `showDrilldown` for an installed app (REST layer caches `config.json`) [src: customviz-upstream].
- **SHOULD** Inline all assets (fonts, SVG, images) so the iframe loads nothing external; the viz runs in a sandboxed iframe with no `window.parent` access [src: customviz-upstream].
- **SHOULD** Respect light and dark themes with `VisualizationAPI.addThemeListener`; give option defaults in code because the defaults declared in `optionsSchema` may be missing when the visualization runs [src: customviz-upstream].
- **INFO** Legacy API (`SplunkVisualizationBase`, RequireJS `visualization_source.js`) still loads in Simple XML but produces the warning above; the upstream skill documents a migration from `updateView` to `render()` [src: customviz-upstream]. Official legacy file layout was not fetched (unverified here).
- **INFO** Cloud private-app install of a viz app goes through ACS plus AppInspect, not the Splunk Web upload alone (upstream statement) [src: customviz-upstream]. See `cloud-requirements.md`.
- **MUST** Every stanza in `visualizations.conf` has its folder `appserver/static/visualizations/<stanza name>/` with the built `visualization.js`, and the stanza name uses lowercase letters, digits and underscores. A stanza without its folder is never offered in the picker (`lint_app.py` EXT078) [src: customviz-upstream].
- **INFO** In `config.json`, drilldown events need `hasEventHandlers: true` together with `showDrilldown: true`, and an `editor.select` control takes `editorProps.values`, not `items` [src: customviz-upstream].
- **SHOULD** Make a custom visualization usable without a mouse and in both themes: interactive elements reachable by keyboard, `role="img"` and an `aria-label` on a canvas, text contrast of at least 4.5:1, animation that honours `prefers-reduced-motion` [src: customviz-upstream].
- **INFO** For building a visualization step by step, Splunk's own `custom-visualization-builder` skill goes further than this section.

## 10. Splunk UI Toolkit (React) in brief

- **INFO** `npx @splunk/create` scaffolds a React Splunk app; needs "Yarn >= 1.2" and "Node >= 22". Result: `packages/<page>` (React page) and `packages/<app>` (the Splunk app). `yarn && yarn build`, then in the app package `yarn link:app` (symlinks into `$SPLUNK_HOME/etc/apps`), restart Splunk, `yarn start` to watch [src: npm-create].
- **INFO** Modes: default (app monorepo), `--mode=standalone`, `--mode=dashboard-studio-extension` [src: npm-create].
- **INFO** Unverified: where the bundle lands inside the app and how a page is registered as a view. The splunkui.splunk.com pages are a JavaScript site that could not be read for this skill. Read the generated `default/data/ui/views/*.xml` and `appserver/static/` in the scaffolded project, and the "Generated Splunk app code" and "Packaging a @splunk/create app" pages, before writing registration code.
- **MUST** React apps still obey section 8 (no hotlinked Splunk files, no iframes) and Cloud bundling rules; run AppInspect on the final `.tgz`.
- **SHOULD** Use React only when a dashboard cannot do the job; it adds a Node build to packaging (`packaging-and-release.md`, `testing-and-ci.md`).

## 11. Static asset caching and `[install] build`

- **MUST** Increment `[install] build` in `default/app.conf` whenever anything under `appserver/static` changes, and change both `version` and `build` every release. Reason: with a new version of the app, browsers would otherwise reuse their cached copies of the old static files. Must be a positive integer [src: appconf-spec, cloudready].
- **INFO** Splunk caches static files on client and server. Refresh client assets with `http://<host>:<mport>/<locale>/_bump` or by clearing the browser cache; refresh server data and reloadable handlers with `/debug/refresh`; restart if neither works [src: assetcaching].
- **INFO** Development only: `[settings] cacheEntriesLimit = 0` and `cacheBytesLimit = 0` in `web.conf` disable the splunkd cache. Keep these settings out of production environments. Do not ship them (`web.conf` allows few stanzas in Cloud apps) [src: assetcaching, cloudready].

## 12. Dashboard performance

- **SHOULD** One transforming base search per dashboard, post-process (or `ds.chain`) panels from it (sections 5 and 6) [src: simplexml-searches, studio-chain].
- **SHOULD** Default time ranges as narrow as the use case allows. The docs say not to stay on the default Last 24 hours time range when the last hour of data is all you need to see. [src: quick-tips]
- **SHOULD** Scope every panel search by index (macro) and sourcetype; filter on indexed or default fields first [src: quick-tips, write-better].
- **SHOULD** Prefer `tstats` on indexed fields or accelerated data models for count panels; data models must ship unaccelerated (see `knowledge-objects.md`) so the panel may be slow until an admin enables acceleration [src: tstats, cloudready].
- **SHOULD** Avoid real-time searches and short auto-refresh. Studio: users without capability `auto_refresh_dashboards` get no auto refresh; scheduled and real-time searches refresh regardless [src: studio-resources]. Simple XML dashboard-level `refresh` "will re-run all searches" [src: simplexml-ref].
- **SHOULD** For heavy panels, back them with a scheduled report (`<search ref="...">`, or `ds.savedSearch` in Studio) so users read cached results; `<cache>` accepts `true|false|scheduled|[integer seconds]` [src: simplexml-ref, studio-compare].
- **SHOULD** Keep inputs' populating searches narrow in time and never real-time [src: simplexml-ref, quick-tips].

## 13. Silent failures and gotchas

| Symptom | Cause | Fix |
|---|---|---|
| Dashboard works on 8.1 but custom JS breaks | No `version="1.1"` or jQuery < 3.5 code | Add `version="1.1"`, port code [src: jquery] |
| Post-process panel shows partial data, no error | Non-transforming base hit the 500,000-event cap | Make base transforming or add `\| fields` [src: simplexml-searches] |
| Post-process panel ignores its time range | Time modifiers on post-process searches are ignored | Put earliest/latest on the base [src: simplexml-ref] |
| Nav change has no effect | Cached nav | `/debug/refresh` [src: nav-howto] |
| Old JS/CSS served after upgrade | `build` not bumped | Bump `[install] build` [src: appconf-spec] |
| Custom JS runs before panels exist | Missing `simplexml/ready!` gate | Add it to `require` [src: modifydash] |
| Studio panel shows "incorrectly configured" | Grid row width not 1440 | Recompute widths [src: converter-upstream] |
| Token with quotes breaks search | Missing `\|s` | Use `$tok\|s$` [src: simplexml-tokens] |
| Report link in nav opens in Search | `view` not set on `<saved>` and none on the saved search | Set `view=` or `request.ui_dispatch_view` [src: nav-howto] |
| Viz missing after install | Custom viz needs restart for config.json, or Splunk below 10.4 | Restart; check version [src: customviz-upstream] |

## 14. Verify

```bash
# 1. Every Simple XML root declares version 1.1
grep -L 'version="1.1"' default/data/ui/views/*.xml   # lists offenders (Studio files show version="2")
# 2. No local/, no local.meta, no html dashboards
test ! -d local && test ! -f metadata/local.meta && test ! -d default/data/ui/html
# 3. Studio JSON parses
python3 - <<'E'
import re,json,glob
for f in glob.glob('default/data/ui/views/*.xml'):
    t=open(f).read()
    m=re.search(r'<definition><!\[CDATA\[(.*?)\]\]></definition>',t,re.S)
    if m: json.loads(m.group(1)); print('ok',f)
E
# 4. AppInspect (cloud + standard)
splunk-appinspect inspect <pkg>.tgz --included-tags cloud
```
Then open the app in Splunk, visit `/debug/refresh`, and confirm the default view, each dashboard, and the browser console for JS errors. See `packaging-and-release.md` and `scripts/lint_app.py` for automated checks.

## Sources
- anatomy: https://dev.splunk.com/enterprise/docs/developapps/createapps/appanatomy
- nav-howto: https://dev.splunk.com/enterprise/docs/developapps/createapps/addnavsplunkapp
- nav-ref: https://dev.splunk.com/enterprise/reference/dashboardnav
- cloudready: https://dev.splunk.com/enterprise/docs/planapps/cloudready
- appinspect: https://dev.splunk.com/enterprise/reference/appinspect/appinspectcheck
- simplexml-ref: https://help.splunk.com/en/splunk-enterprise/create-dashboards-and-reports/simple-xml-dashboards/10.4/simple-xml-reference
- simplexml-searches: https://help.splunk.com/en/splunk-enterprise/create-dashboards-and-reports/simple-xml-dashboards/10.4/create-dashboards-with-simple-xml/searches-power-dashboards-and-forms
- simplexml-tokens: https://help.splunk.com/en/splunk-enterprise/create-dashboards-and-reports/simple-xml-dashboards/10.4/drilldown-and-dashboard-interactivity/token-usage-in-dashboards
- drilldown: https://help.splunk.com/en/splunk-enterprise/create-dashboards-and-reports/simple-xml-dashboards/10.4/drilldown-and-dashboard-interactivity/use-drilldown-for-dashboard-interactivity
- studio-rest: https://help.splunk.com/en/splunk-enterprise/create-dashboards-and-reports/dashboard-studio/10.4/manage-dashboards
- studio-def: https://help.splunk.com/en/splunk-enterprise/create-dashboards-and-reports/dashboard-studio/10.4/source-code-editor/what-is-a-dashboard-definition
- studio-compare: https://help.splunk.com/en/splunk-enterprise/create-dashboards-and-reports/dashboard-studio/10.4/introduction-to-splunk-dashboard-studio/what-is-splunk-dashboard-studio
- studio-chain: https://help.splunk.com/en/splunk-enterprise/create-dashboards-and-reports/dashboard-studio/10.4/use-data-sources/chain-searches-together-with-a-base-search-and-chain-searches
- studio-datasource: https://help.splunk.com/en/splunk-enterprise/create-dashboards-and-reports/dashboard-studio/10.4/use-data-sources/data-source-options-and-properties
- studio-resources: https://help.splunk.com/en/splunk-enterprise/create-dashboards-and-reports/dashboard-studio/10.4/manage-dashboards/manage-dashboard-resource-consumption
- jquery: https://dev.splunk.com/enterprise/docs/developapps/visualizedata/updatejquery
- webframework: https://dev.splunk.com/enterprise/docs/developapps/visualizedata/usewebframework
- modifydash: https://dev.splunk.com/enterprise/docs/developapps/visualizedata/usewebframework/modifydashboards
- assetcaching: https://dev.splunk.com/enterprise/docs/developapps/manageknowledge/assetcaching
- lantern-html: https://lantern.splunk.com/Splunk_Platform/Product_Tips/Searching_and_Reporting/Updating_deprecated_HTML_dashboards
- appconf-spec: https://help.splunk.com/en/splunk-enterprise/administer/admin-manual/10.4/configuration-file-reference/10.4.1-configuration-file-reference/app.conf
- npm-create: https://www.npmjs.com/package/@splunk/create
- quick-tips: https://help.splunk.com/en/splunk-enterprise/search/search-manual/10.4/optimize-searches/quick-tips-for-optimization
- write-better: https://help.splunk.com/en/splunk-enterprise/search/search-manual/10.4/optimize-searches/write-better-searches
- tstats: https://help.splunk.com/en/splunk-enterprise/spl-search-reference/10.4/search-commands/tstats
- customviz-upstream, converter-upstream: Splunk agent skills `custom-visualization-builder` and `splunk-dashboard-converter` (Apache-2.0, commit 0b73ff9), not official documentation

# Acme Widget

Collects and visualises Acme Widget events.

## Requirements

- Splunk Enterprise or Splunk Cloud Platform: <supported versions>
- Python used by the extension points: 3.13
- Dependencies: <other apps/add-ons this app needs, with versions>

## Installation

Where to install in a distributed deployment:

| Tier | Install? | Why |
|---|---|---|
| Search head | <yes/no> | dashboards, searches, commands, alert actions |
| Indexer | <yes/no> | index-time props/transforms |
| Heavy forwarder / IDM | <yes/no> | data inputs |

## Configuration

<Steps after install: setup page, credentials, inputs, index macro `acme_widget_index`.>

## What it ships

<Sourcetypes, saved searches (with schedule), lookups, roles/capabilities, outbound connections.>

## Troubleshooting

`index=_internal source=*acme_widget*` shows this app's own logs.

## Support

<Contact or issue tracker.>

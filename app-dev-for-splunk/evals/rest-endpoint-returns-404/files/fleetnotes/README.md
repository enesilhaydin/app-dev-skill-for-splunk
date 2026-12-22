# Fleet Notes

Operators attach short notes to vehicles; the notes show up on the fleet dashboards.

- Notes are stored in the KV Store collection `fleetnotes_notes`.
- The dashboard talks to the custom REST endpoint `/fleetnotes/notes` (GET lists notes, POST adds one).
- Tested on Splunk Enterprise 10.2.

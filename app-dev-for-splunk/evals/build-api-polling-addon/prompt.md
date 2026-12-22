---
tags: [app-dev-for-splunk]
max_turns: 60
timeout_seconds: 1800
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

I need a Splunk add-on that pulls audit events from our ticketing system's REST API every 5 minutes and indexes them. The API is https://tickets.example.com/api/v2/audit?since=<ISO timestamp>, auth is a bearer token, and it returns a JSON array of objects with `id`, `timestamp`, `actor`, `action` and `target`. It has to run on our Splunk Cloud stack (Victoria) and on the on-prem Splunk Enterprise 9.4 search head cluster we still have. Call the app `ticketwatch`. Please build it in the current directory and get it to the point where I can upload it, and tell me what I still have to do myself.

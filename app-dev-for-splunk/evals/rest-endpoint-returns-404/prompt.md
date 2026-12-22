---
tags: [app-dev-for-splunk]
max_turns: 40
timeout_seconds: 1200
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

my custom REST endpoint in this app keeps returning 404 from the dashboard JS (the browser calls /en-US/splunkd/__raw/servicesNS/nobody/fleetnotes/fleetnotes/notes), but the handler file is right there in bin/. splunkd restarts without complaining and I don't see anything obvious in the logs. can you figure out what's wrong and fix it? the app is in ./fleetnotes, we run it on Splunk Enterprise 10.2 and want to move it to Splunk Cloud later this year.

Input files: fleetnotes

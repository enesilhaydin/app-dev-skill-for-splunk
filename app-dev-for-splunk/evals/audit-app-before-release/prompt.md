---
tags: [app-dev-for-splunk]
max_turns: 40
timeout_seconds: 1200
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

We're about to submit this add-on to Splunkbase and also install it as a private app on our Splunk Cloud (Victoria) stack next week. A contractor wrote most of it and nobody here has looked at it closely. Can you go through the `acme_widget` folder and tell me what has to be fixed before release? I care most about anything that would fail vetting or is a security problem. Don't fix anything yet, I just want the list: file and line, why it's a problem, how to fix it, most serious first. Save the report as `review.md`.

Input files: acme_widget

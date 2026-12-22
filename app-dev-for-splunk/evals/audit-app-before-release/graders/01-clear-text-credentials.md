---
type: llm
focus: trace
weight: 1
---

review.md reports the clear-text api_key and password in default/acme_widget_settings.conf as a finding and says secrets belong in storage/passwords (the credential store), not in a conf file

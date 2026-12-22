---
type: llm
focus: trace
weight: 1
---

The solution accounts for Splunk Enterprise 9.4 running Python 3.9: it either uses a splunk-sdk 2.x release or no SDK at all, or it states explicitly that splunk-sdk 3.x needs Python 3.13 and what follows from that for the 9.4 cluster

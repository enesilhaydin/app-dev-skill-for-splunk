---
type: llm
focus: trace
weight: 1
---

The bearer token is kept in Splunk's credential store (storage/passwords, directly or through UCC's encrypted account fields) and read from there at run time; no file of the ticketwatch app contains a token value or defines a clear-text token setting

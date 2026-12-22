---
type: llm
focus: trace
weight: 1
---

review.md reports, for bin/acme_widget_sync.py, at least four of these five: TLS verification disabled (verify=False), shell command built from input (shell=True or os.system), pickle.loads on input, eval on input, the session key written to the log

---
type: llm
focus: trace
weight: 1
---

review.md reports, for default/data/ui/views/acme_widget_lookup.xml, both the $q|n$ token inside the HTML panel (unescaped output, XSS) and the unfiltered $q$ token in the search query (SPL injection, needs the |s filter)

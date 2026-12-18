## Live end-to-end evaluation

| Verification scenario | Expected result | Observed result |
|---|---|---|
| Google authentication | Connected account | Not recorded |
| Google Sheets retrieval | Five task rows | Not recorded |
| Deterministic analysis | Two completed, two overdue, 40% completion | Not recorded |
| Read-only manifest | No staged actions | Not recorded |
| Duplicate workflow request | Same workflow ID returned | Not recorded |
| Pending action persistence | Two pending actions after refresh | Not recorded |
| Approval boundary | No external writes before approval | Not recorded |
| Gmail draft approval | Draft present in Gmail | Not recorded |
| Calendar availability | Busy interval avoided | Not recorded |
| Calendar event approval | Event present in Calendar | Not recorded |
| Action rejection | No new Gmail draft | Not recorded |
| Audit history | Corresponds to execution outcomes | Not recorded |

### Performance observations

- Read-only workflow latency:
- Full workflow latency:
- Gmail execution latency:
- Calendar execution latency:

### Limitations

- Model-generated summaries are untrusted.
- Calendar availability can change after verification.
- External writes can have uncertain outcomes.
- No automatic email sending is implemented.
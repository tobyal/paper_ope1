# Leakage audit

```json
{
  "status": "PASS",
  "windows": 544,
  "checks": [
    "target_containment",
    "event_groups",
    "grid_pairing"
  ],
  "future_mutation_windows": [
    "virtual_000_PF_20040101_L46",
    "virtual_000_PF_20040422_L46",
    "virtual_000_PF_20040711_L46",
    "virtual_000_PF_20190218_L46",
    "virtual_000_PF_20190829_L46",
    "virtual_000_PF_20200422_L46"
  ],
  "future_mutation_fields": [
    "EVI",
    "NDVI",
    "QA",
    "response_label"
  ]
}
```

Evaluation is gated on this audit. Fixed window eligibility is not recomputed in the target-mutation test.

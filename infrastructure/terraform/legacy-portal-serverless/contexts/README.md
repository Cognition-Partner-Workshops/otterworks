# Per-service contexts

One `<context>.json` per ported service, shaped `{"<context>": {"schema": "...", "route_prefix": "...", "routes": [...]}}`.
`routes` is optional: when set, the HTTP API gets exactly those route keys (for example `GET /api/feedback`)
instead of `ANY <prefix>` and `ANY <prefix>/{proxy+}`. `LP_CONTEXTS=a,b make lp-up RUN=...` merges the
selected files into `var.contexts`, so each service owns its own file and sibling changes never overlap.

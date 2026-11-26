# Guardrails: Checklist

## Non-functional requirements

| Area | Target | Notes |
|---|---|---|
| Latency (p95 added by this layer) | … ms | … |
| Throughput | … requests/s | … |
| Availability | … | Depends on fail mode |
| Security | … | … |
| Multi-tenancy | … | What is kept separate per tenant |

## Risks and limits

| Risk or limit | Impact | Mitigation |
|---|---|---|
| … | … | … |

## Anti-patterns

- **…:** why it fails, and what to do instead.

## Production-readiness checklist

For teams taking this layer beyond the reference skeleton.

- [ ] Fail mode chosen and documented for your environment
- [ ] Timeouts set and tested under load
- [ ] Tested on your own data, not only the samples in this repo
- [ ] Monitoring and alerting in place
- [ ] No raw personal data in logs
- [ ] Per-tenant configuration verified
- [ ] …

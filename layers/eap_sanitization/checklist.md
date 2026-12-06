# Sanitization & Tokenization: Checklist

## Non-functional requirements

Targets to start from, not measurements. Replace them with your own numbers.

| Area | Target | Notes |
|---|---|---|
| Latency (p95 added by this layer) | 20 ms regex; 200 ms Presidio; 500 ms cloud | Depends on text length and detectors. Measured per text of about 190 characters (p50): regex p95 0.75 ms, Presidio p95 52 ms. Presidio's first request after start is slower |
| Memory | About 700 MB per process with Presidio | Measured once on one developer machine, with `en_core_web_lg`. Loading it takes a few seconds, so load it at start |
| Throughput | Same as the pipeline | Cloud rate limits can be the bottleneck |
| Availability | Same as the pipeline | Fails closed: if a detector or the vault is down, requests are blocked |
| Security | Vault encrypted at rest and in transit; access logged | The in-memory vault has neither; it is for demos |
| Multi-tenancy | Vault scopes per tenant; per-tenant config and keys | The tenant comes from the pipeline and the session ID from the server, never from text |
| Retention | Vault entries expire; erasure by scope | Match your retention policy |

## Risks and limits

| Risk or limit | Impact | Mitigation |
|---|---|---|
| Detectors miss personal data | It reaches the provider | Combine detectors; measure recall on your own data; review samples |
| Regex misses most names and addresses | Same | Add Presidio or a cloud detector. Presidio found 164 of 191 names on public data, against 23 for regex |
| Presidio alone misses dates of birth and some formats | Same | Run it with regex, not instead of it: both together hid 74% of values, each alone 52 to 55% |
| No detector here hides whole addresses | Street and city names reach the model | An address detector of your own, or a cloud detector, measured on your data |
| False positives | Replies lose meaning | `min_score`; allow lists; per-label strategy |
| Mostly English in v0.1 | Other languages are missed more often | Choose detectors for your languages, and measure |
| The model alters a placeholder | The user sees a token | Tolerant matching; tokens that are still well formed are flagged, others stay unnoticed |
| A phrase such as "Person 1" is restored by accident | Odd text for the user | Only for tokens that exist in the scope |
| Content added after `pre` | It isn't scanned | Sanitize at the source, or in the Agent / Tool Gateway layer |
| Images, audio, and files | They aren't scanned | Convert to text first, or block them |
| Context identifies a person | Tokens don't help | Limit what is sent; use a private model |

## Anti-patterns

- **Claiming "no personal data reaches the model":** no detector supports it. Say what is measured.
- **Failing open to keep the chatbot up:** one detector outage sends everything unprotected. Block, or route to a private model.
- **Falling back to regex when the main detector fails:** protection drops and nobody notices.
- **Keeping tokens forever:** the vault becomes a database of personal data. Expire them.
- **One shared vault scope:** one tenant's `<EMAIL_1>` resolves to another's.
- **Restoring everywhere:** values end up in links, tool calls, or logs. Restore only in the reply to the user.
- **Logging the prompt to debug the sanitizer:** the log is now the leak. Use synthetic prompts.
- **Choosing a cloud detector to avoid sending data to a cloud model:** the data still leaves. Check that the account is approved for it.

## Production-readiness checklist

For teams taking this layer beyond the reference skeleton.

**Detection**
- [ ] Recall and precision measured on your own data, per label and language
- [ ] Custom patterns for your own identifiers
- [ ] A process for reporting and fixing missed data
- [ ] Evasion tests: spacing, look-alike characters, encodings

**Vault**
- [ ] Encrypted store with managed keys and rotation
- [ ] Expiry and erasure tested
- [ ] Access limited and logged
- [ ] Cross-tenant and cross-user lookups tested and refused

**Local models, if used (such as Presidio)**
- [ ] Model version pinned, and recall measured again when it changes
- [ ] Memory and start time fit your instances
- [ ] No network access at runtime, tested with the network blocked

**Cloud detectors, if used**
- [ ] The account is approved for this data: region, retention, contract
- [ ] Private network path
- [ ] Request and response logging is off or protected
- [ ] Limits, quotas, and cost checked against peak load

**Operations**
- [ ] Fail modes chosen and documented for your environment
- [ ] Timeouts set and tested under load
- [ ] Alerts on failures, on unrestored tokens, and on a sudden drop in findings
- [ ] No raw personal data in logs, traces, or error reports
- [ ] Per-tenant configuration verified

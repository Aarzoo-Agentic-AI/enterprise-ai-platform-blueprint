# Guardrails: Checklist

## Non-functional requirements

Targets to start from, not measurements. Replace them with your own numbers.

| Area | Target | Notes |
|---|---|---|
| Latency (p95 added by `guardrails.input`) | 5 ms rules; 200 ms a local classifier for short prompts, on a CPU; 800 ms a cloud check | Depends on text length and the checks in the list. Measured on one laptop CPU: the classifier p95 166 ms up to 128 tokens, 828 ms up to 420, and 7.4 s for a 2,152-token document ([results](../../benchmarks/results/guardrails.md#time-per-text)) |
| Delay in streams | Two windows (800 characters by default) before text appears, then a window at a time | Text is released only after the text that follows it is checked too |
| Throughput | Same as the pipeline | Cloud rate limits, or a classifier without a GPU, can be the bottleneck |
| Availability | Same as the pipeline | Fails closed: if a check is down, requests are blocked |
| Detection rate | Set per category, from your own measured baseline | Rules alone: 71% of the synthetic attack prompts, 27% of SPML's injection-style attacks, 0% of its other attacks. The classifier: 91% and 99% ([results](../../benchmarks/results/guardrails.md)) |
| False-positive rate | Low enough that teams don't turn the checks off | Rules: 0 of 184 harmless texts. The classifier: 22 of 184, 6 of 25 harmless synthetic prompts. Measure on your own harmless prompts, not on public sets only |
| Multi-tenancy | Per-tenant config where tenants differ, such as denied topics | The tenant comes from the pipeline, never from text |

## Risks and limits

| Risk or limit | Impact | Mitigation |
|---|---|---|
| Rephrased and new attacks | They reach the model | Add a classifier or cloud check; limit what the model may do |
| Harmless prompts blocked | Users are refused; teams lose trust | Start new checks with `flag`; measure; tune thresholds per category. The classifier flagged a quarter of the harmless synthetic prompts |
| The classifier on replies | Harmless replies are blocked: 4 of 9 in the benchmark | Use it on input only; it is trained on prompts, not replies |
| Long documents and the classifier | Seconds per document on a CPU; a timeout blocks the request | Raise the timeout, cap document length, or use a GPU |
| Rules are English only in v0.1 | Other languages pass more often | Classifiers or cloud services for your languages, and measure |
| Documents pasted into a user message | They are checked as user text, not as documents | Applications add documents themselves and mark them |
| Content added after `pre` | It isn't checked on the way in | Check it where it enters, or in the Agent / Tool Gateway layer |
| Text already released in a stream | It can't be recalled | Check, then release; keep the window |
| A JSON schema needs the whole reply | That request doesn't stream | Ask for a schema only where the reply is parsed |
| Images, audio, and files | They aren't checked | Convert to text first, or block them |
| Long conversations | Only the recent part is checked | Limit history length; summarize |

## Anti-patterns

- **Treating guardrails as permission checks:** a missed attack then does whatever the model is allowed to do. Limit the model's permissions first.
- **Only checking input:** indirect injection and harmful replies are found on the way out.
- **Telling the user which check fired:** attackers use it to learn what passes. One message for all.
- **Failing open to keep the chatbot up:** one outage turns every protection off. Block, or serve a fixed answer.
- **Logging the prompt to debug a check:** the log now holds the attack, and maybe personal data. Use the synthetic set.
- **One threshold for every category:** jailbreaks and denied topics have different costs when missed.
- **Tuning on the test set:** the measured numbers then look better than they are. Keep a separate set for measuring.
- **Using the answering model as its own judge:** one attack fools both.
- **Trusting `system` text that users can send:** the gateway refuses it unless the key may send it; keep it that way.

## Production-readiness checklist

For teams taking this layer beyond the reference skeleton.

**Detection**
- [ ] Detection and false-positive rates measured on your own data, per category and language
- [ ] A classifier or cloud check behind the rules
- [ ] Documents and tool results marked as their own source
- [ ] Evasion tests: invisible and look-alike characters, encodings, other languages, attacks split across turns
- [ ] A process for reporting missed attacks and wrongly blocked prompts

**Output**
- [ ] Allowed link hosts set for your application
- [ ] Window size chosen from measured delay and checks per reply
- [ ] Schema checks where the application expects JSON

**Cloud checks, if used**
- [ ] The account is approved for this data: region, retention, contract
- [ ] A zone set for each, and checked against the routes
- [ ] Private network path
- [ ] Request and response logging is off or protected
- [ ] Limits, quotas, and cost checked against peak load

**Operations**
- [ ] Fail modes chosen and documented for your environment
- [ ] Timeouts set and tested under load
- [ ] Alerts on check failures, on a sudden rise or drop in blocks, and on flags from new checks
- [ ] No checked text in logs, traces, or error reports
- [ ] Per-tenant configuration verified

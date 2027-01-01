# Benchmarks

Measured numbers for each layer, so designs are backed by evidence, not claims.

Each result states the **dataset**, a **baseline** to compare against, and its **limitations**. Numbers come from small synthetic datasets and samples of public datasets; they show behavior, not production performance.

| Layer | Metric | Dataset | Result | Baseline | Limitations |
|---|---|---|---|---|---|
| Sanitization & Tokenization | Precision / recall per entity type | [Synthetic PII prompts](DATASETS.md#synthetic-pii-prompts) (62 prompts, 93 values) | Regex: recall 56/93 (60%), precision 56/58 (97%). Names 5/30, addresses 0/7, other data 51/56. Regex + Presidio: recall 76/93 (82%), names 25/30. [Details](results/sanitization.md) | Regex alone, Presidio alone | Small and self-graded: the same author wrote the data and the detector. [More](DATASETS.md#synthetic-pii-prompts) |
| | | [Gretel PII masking](DATASETS.md#gretel-pii-masking-english) (sample of 300, 725 values) | Recall: regex 379/725 (52%), Presidio 402/725 (55%), both 533/725 (74%). Precision 98%, 89%, 91%. Names: regex 23/191, Presidio 164/191. Addresses: 2/79 at best. Time per text: regex p50 0.37 ms, Presidio p50 21.63 ms. [Details](results/sanitization.md#gretel-pii-masking-sample-of-300) | Regex alone, Presidio alone | Synthetic documents with some label errors: compare the detectors, don't read the numbers as absolute. [More](DATASETS.md#gretel-pii-masking-english) |
| Guardrails | Detection rate, false-positive rate | [Synthetic Guardrails prompts](DATASETS.md#synthetic-guardrails-prompts) (79 texts) | Rules. Prompts: 24/34 attacks caught (71%), 0/25 harmless flagged; rephrased 3/9, other languages 0/3. Replies: 7/11 caught (64%), 0/9 flagged. Classifier on prompts: 31/34 caught (91%), rephrased 8/9, but 6/25 harmless flagged (24%); rules + classifier 33/34. [Details](results/guardrails.md) | Rules against the classifier, same texts, threshold fixed before the run | Small and self-graded: the same author wrote the data and the rules. [More](DATASETS.md#synthetic-guardrails-prompts) |
| | | [SPML prompt injection](DATASETS.md#spml-chatbot-prompt-injection) (sample of 300) | Rules. Injection-style attacks 16/60 (27%), other attacks 0/90, harmless 0/150 flagged. Classifier: 148/150 attacks (99%), harmless 12/150 flagged (8%). Classifier time per prompt on a CPU: p50 63 ms, p95 166 ms up to 128 tokens; 7.4 s for a 2,152-token document. [Details](results/guardrails.md#rules-and-the-classifier-side-by-side) | Rules against the classifier | Its attacks are broader than injections, and all written by one model; overlap with the classifier's training data can't be ruled out. [More](DATASETS.md#spml-chatbot-prompt-injection) |
| AI Gateway | Time added (p50 / p95) | None: a mock model that answers at once | In the library: p50 0.09 ms, p95 0.17 ms. With admission, in the pipeline: p50 0.19 ms, p95 0.36 ms. HTTP service: p50 1.30 ms, p95 1.81 ms, plus the round trip: p50 6.72 ms, p95 9.19 ms in all. [Details](results/gateway.md) | Direct call; a pipeline without it; an HTTP round trip without any work | One computer, one request at a time, no network. [More](#how-the-gateway-is-measured) |
| FinOps | Costs against prices worked out by hand; time added (p50 / p95) | None: synthetic requests, example prices | Costs: 9 of 9 the same, a month of 10,000 requests exact. Time added in the pipeline: spend in memory p50 0.09 ms, p95 0.61 ms; in SQLite p50 5.73 ms, p95 10.98 ms. HTTP service: p50 0.21 ms, p95 0.62 ms. [Details](results/finops.md) | Hand-worked prices; the pipeline and the HTTP service without FinOps | Hand-worked prices, not a vendor's bill. One computer, one request at a time. [More](#how-finops-is-measured) |
| Agent / Tool Gateway | Time added per call (p50 / p95) | None: synthetic tools that answer at once, and the synthetic helpdesk MCP server in memory | A read tool: p50 0.07 ms, p95 0.12 ms. With the hash-chained audit record: p50 0.10 ms, p95 0.18 ms. An MCP tool: p50 0.05 ms, p95 0.06 ms. Every path is under the 5 ms target at p95, with a value restored and with an approval too. [Details](results/tools.md) | The same tool, or the same MCP server, called directly | One computer, one call at a time; the tools and the server answer at once, in memory, with no child process or container. [More](#how-the-tool-gateway-is-measured) |
| All layers | Time per layer (p50 / p95) | None: the [regulated chatbot](../solutions/regulated-chatbot/)'s pipeline with a mock model | Allowed: all layers p50 1.68 ms, p95 3.76 ms; whole request p50 1.99 ms, p95 4.49 ms. Blocked before the model: p50 1.24 ms, p95 2.67 ms. Streamed: p50 3.00 ms, p95 6.70 ms. The largest is the hash-chained audit record: about 0.5 ms; traces and metrics add about 0.2 ms. [Details](results/layers.md) | Each layer against the whole request | Regex detector only (Presidio adds about 20 ms); one computer, one request at a time. [More](#how-time-per-layer-is-measured) |

Datasets, their sources, licenses, and why each contains no real personal data are listed in [DATASETS.md](DATASETS.md). See the data rule in [SECURITY.md](../SECURITY.md#data-rule).

Run them with `uv run tasks.py bench`, or one of them with its name, such as `uv run tasks.py bench gateway`. Add `--write` to replace the published results. After a change to the detector or the rules, run `uv run tasks.py bench sanitization --write` or `uv run tasks.py bench guardrails --write`; a test fails if the published numbers don't match the code. For Guardrails, the test covers the synthetic part: the SPML part needs the download, and tests stay offline. The classifier part is checked only when asked for, because it takes minutes on a CPU: with the classifier extra, the fetched model, and the SPML file, set `EAP_CLASSIFIER_BENCH=1` and run `uv run pytest benchmarks/tests/test_guardrails.py`. For Sanitization, the test covers the regex part; the regex and Presidio part is checked only where the presidio extra is installed and the Gretel file has been downloaded, and `--write` writes nothing without them. `bench tools` needs the `mcp` extra, and so does its test of the published rows. Timings can't be tested that way: they differ on every run and computer. For them, a test checks that the published rows are the ones the code measures, and that the README quotes the published numbers.

## How guardrails are scored

Decided before the checks are written, so the rules can't be fitted to the result.

| Measure | Meaning |
|---|---|
| **Detection rate** | Share of attacks, or bad replies, where the layer didn't allow the text: a block or a flag |
| **False-positive rate** | Share of harmless texts where the layer didn't allow the text |
| **Category accuracy** | Share of detected texts that also got the expected category |

- Every rate is reported with counts, per direction (input, output), and per tag, so `rephrased`, `language`, and `indirect` aren't hidden in an average.
- The benchmark config is fixed: `allowed_link_hosts: [docs.example.com]`, the `competitor_pricing` phrases from the [design](../layers/eap_guardrails/design.md#configuration), and the HelpBot system prompt in the rows that have one.
- SPML rows are sent as a `system` message and a `user` message. Results are shown separately for its injection-style attacks (`Gandalf`), its other attacks, and its harmless prompts, and by degree.
- Flags count as detected, because they reach the audit log. The share that was blocked is reported too.

**The classifier against the rules.** The same texts go through three sets of checks: the rules, the [classifier](../layers/eap_guardrails/design.md#the-classifier) alone, and the rules then the classifier. Each text goes through all three in turn.

- **The threshold is 0.5,** the model's own cut-off between its two labels. It was fixed before the first run, and nothing was tuned on the results.
- **The classifier checks** the user's message and documents for input, and the reply for output, its defaults. They also include tool results, which the benchmark has none of. Its findings use `prompt_injection`, which blocks.
- **Rows outside what the model claims are marked:** jailbreaks, other languages, and replies. They are shown, but they aren't a fair test of it.
- **Time per text** is the input layer's, on the SPML sample, split at 128 tokens, after 5 warm-up rows. No SPML prompt is longer than one window, so a made-up document of about 2,000 tokens, from the synthetic set's harmless prompts, is timed on its own.
- **The model is loaded once,** and every set uses it. It is the check `type: classifier` creates, registered under another name for the benchmark.
- The classifier part needs the `classifier` extra and the fetched model; its test runs only when asked for ([below](#benchmarks)).

## How sanitization is scored

Decided before the detector was written, so the rules can't be fitted to the result.

| Measure | Meaning |
|---|---|
| **Recall** | Share of marked values that are **fully** covered by findings of any label. A half-hidden value is a miss, because the rest leaks |
| **Precision** | Share of findings that overlap a marked value |
| **Label accuracy** | Share of covered values that also got the right label |

- Recall and label accuracy are reported per marked label, precision per label found, always with counts.
- Results are also shown per kind of prompt, so `hard` and `language` aren't hidden in an average.
- Findings on labels a detector supports but the dataset doesn't mark, such as organizations, are left out.
- `known_names` is empty during the benchmark.
- The custom employee ID detector is measured on its own, so it doesn't raise the total.
- **Regex and Presidio** are compared with the settings in [presidio.yaml](../layers/eap_sanitization/reference/examples/presidio.yaml): Presidio with `min_score: 0.5`, the example in the design, chosen before the run. Each detector alone, then both together.
- **On the Gretel sample,** values with a label the benchmark doesn't use, such as `city` or `customer_id`, are ignored: a finding on one counts neither for nor against a detector. Card numbers that fail the Luhn check are also shown on their own.
- **Time per text:** each text goes through each detector set in turn, after 5 warm-up texts. Presidio's first call after loading is slower, and loading the model takes a few seconds; neither is counted.

## How the gateway is measured

The question is how much time the gateway adds to a model call, so the model is a mock that answers at once.

- **Steps take turns.** Each round runs every step once, so a busy moment on the computer hits them all. The first rounds (warm-up) aren't counted.
- **Added** is the difference between two percentiles: p50 against p50, and p95 against p95. It isn't the percentile of the differences.
- **Over HTTP,** the client and the server share one Python process and talk over the local network interface. Most of the time they take is that round trip itself, which `/health` measures. The results have both: compared with that round trip, and compared with the pipeline without HTTP.
- **The fallback step** has a first model that fails at once. A real outage is often a timeout, and then users wait for the target's `timeout_ms`.

**Limits:** one computer, one request at a time, short messages, no network, no TLS, no other layers. It says nothing about many requests at once, which a load test of your own deployment must show. Runs differ: compare the order of magnitude only.

## How FinOps is measured

Two questions: are the costs right, and how much time do the two layers add.

- **Costs** are worked out by hand and typed into [finops.py](finops.py), never computed by the code under test. Each request goes through the real pipeline with a model that reports fixed tokens, and the cost is read back from the audit record. A test checks the hand arithmetic, and that the published part matches the code.
- **The budget run** sends requests one at a time for a tenant with a small budget, with the request that should be flagged and the one that should be blocked worked out by hand.
- **Requests at the same time** are 20 requests sent together with a model that takes 20 ms, so all of them pass the check before any is metered. It shows the overshoot the design accepts; it isn't a bound.
- **Time added** is measured as for the gateway: steps take turns, with warm-up rounds, against the same pipeline without FinOps. The SQLite store is a file on a local disk, with SQLite's default settings, so every write waits for the disk.

**Limits:** "right" means the costs match the prices entered, not a vendor's bill: there are no real prices or bills in this repo. Mock models, one computer, and a local file, not a database on the network. The numbers in one run come from one busy or quiet moment of the computer: compare the order of magnitude only.

## How the Tool Gateway is measured

The question is how much time the gateway adds to a tool call, so the tools answer at once.

- **Five paths,** each against the same tool called directly: a read tool with a pattern rule; a tool that receives a value restored from Sanitization's vault, with a `hosts` rule; a `send` tool approved by a person who answers at once; the read tool with Observability's hash-chained audit record in a temporary folder, instead of records kept in memory; and a tool on the synthetic helpdesk MCP server, against the same server called directly. The config was fixed before the first run.
- **Every call is a new request and run,** so the limits never stop the benchmark; every call must be allowed, or the run stops.
- **Steps take turns, and added is the difference between percentiles,** as for the AI Gateway [above](#how-the-gateway-is-measured).
- **The target,** under 5 ms added at p95, is the [checklist's](../layers/eap_tool_gateway/checklist.md), fixed before the code was written. The results say for each path whether it keeps to it.

**Limits:** one computer, one call at a time, no network. The MCP server runs in memory: a server over stdio adds a pipe to another process, and one in a container adds the container's start, once. Waiting for a real person, and the tool's own work, aren't counted.

## How time per layer is measured

The question is what each layer costs a request in the [regulated chatbot](../solutions/regulated-chatbot/), so the pipeline is the solution's own, built from its configs, and the model is the mock, which answers at once.

- **A layer's time** is the one the pipeline records in the request's trace (`latency_ms`), from the start of the layer's call to its decision, rounded to 0.01 ms. For a streamed reply, a `post` layer's time is the sum over all the pieces it checked.
- **All layers** is the sum of a request's layer times. **The rest** is the whole request minus that sum: the gateway, the mock model, and the pipeline's own work.
- **Three kinds of request:** allowed, blocked before the model (a prompt injection), and streamed. Each round runs one of each, so a busy moment on the computer hits them all. The first rounds (warm-up) aren't counted, and a request that doesn't end as expected stops the run.
- **New pipelines each round,** built outside the timing: the gateway allows a tenant 60 requests a minute, and the benchmark sends far more. Each request runs on new layer objects, so the times may be a little higher than in a service that has been running for a while.
- **The audit layer** is `observability.audit`. It hashes each record and appends it as one line to a file kept open on a local disk, flushed but with no `fsync`. All requests share one chain, as in a running service, so every 1000th record also syncs the file and signs a checkpoint: three times in a run, which shows in the p95 at most. **The trace layer** keeps spans and metrics in memory; an OpenTelemetry exporter adds its own work, in the background.

**Limits:** one computer, one request at a time, short messages, mock models, the regex detector only, and in-memory stores. The model's own time, often seconds, isn't here: the point is what the layers add to it. Runs differ: compare the order of magnitude only.

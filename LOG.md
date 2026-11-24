# Progress Log

What has been built so far, one entry per milestone in [PLAN.md](PLAN.md). A "day" is a milestone in the plan, not a calendar date.

## Status

| Part | State |
|---|---|
| Contracts, pipeline, streaming, mock model, demo, checks | Working |
| Sanitization & Tokenization | Design and test data complete; code not started |
| AI Gateway, Guardrails, FinOps | Not started |
| Nine placeholder layers, reference solution, governance | Not started |

**Next:** Day 6, the sanitization code and first measured numbers.

## Week 1: Foundation and first layer design

### Day 1: Repo foundation

Gives every later piece a place and a common format.

- Main documents: [README.md](README.md), [CONTRIBUTING.md](CONTRIBUTING.md), and [SECURITY.md](SECURITY.md), which includes the rule against real personal data.
- Standard [layer template](templates/layer/), so every layer has the same structure.
- Layer generator: [new_layer.py](scripts/new_layer.py).
- Python workspace (`uv`), where each layer is its own package named `eap_<name>`.

### Day 2: Architecture

Explains the whole platform before building it.

- [Overview](architecture/overview.md): the 13 layers and how they fit together.
- [Principles](architecture/principles.md): 11 design principles.
- [Reference flow](architecture/reference-flow.md): one request step by step, including blocked and failed cases.
- [Deployment patterns](architecture/deployment-patterns.md): ways to deploy, and when to choose each.

### Day 3: Contracts and decisions

Defines the one interface every layer follows.

- Shared types in [contracts/](contracts/): request context, layer decisions, findings, and usage.
- Four decisions a layer can return, strongest first: block, transform, flag, allow.
- Four decision records: [repository structure](adr/0001-repository-structure.md), [shared interface](adr/0002-shared-interface.md), [tech stack](adr/0003-tech-stack.md), and [streaming](adr/0004-streaming.md).

### Day 4: Request pipeline

Runs the layers around the model call for each request. It isn't CI/CD. See [pipeline/](pipeline/).

**4A: Pipeline**
- Four stages: before the model, the model call, after the model, and a final stage that always runs.
- Timeouts, and a choice per layer to block or continue when it fails.
- An audit log that doesn't store prompts, an offline [mock model](providers/mock/), and a demo with small stand-in layers.

**4B: Streaming**
- Replies are checked piece by piece as they arrive, and a layer can hold text back or stop the reply.

**4C: Checks**
- Lint, types, tests, link check, and secret scan in a [reference CI workflow](.github/workflows/ci.yml). It is started by hand, because this repo is a blueprint.
- Optional checks before each commit ([pre-commit](.pre-commit-config.yaml)).

### Day 5: Sanitization design and test data

Designs how personal data is found, hidden from the model, and restored in the reply, and prepares a fair test.

**5A: Design** ([layers/eap_sanitization/](layers/eap_sanitization/))
- Detectors chosen in a config file: regex, Presidio, AWS, or Azure. Planned for v0.1: regex, Presidio, and stubs for AWS and Azure.
- Personal data becomes tokens such as `<PERSON_1>`, which last for one request by default.
- If a detector fails, the request is blocked. Tokens aren't restored inside links.
- Threat notes, limits of regex detection, a worked extension example, and a production checklist.
- The code is a stub.

**5B: Test data** ([benchmarks/](benchmarks/))
- 62 made-up [prompts](benchmarks/data/pii_synthetic.jsonl) with 97 marked answers, a loader, and tests that check the values are reserved, published samples, or made up.
- A public dataset chosen and checked: Gretel PII masking (English), Apache-2.0. [DATASETS.md](benchmarks/DATASETS.md) records its license, privacy check, limits, and the datasets that were rejected.
- [Scoring rules](benchmarks/README.md#how-sanitization-is-scored), set before the detector was written.

**Week 1 review**
- Complete, with these changes to the plan: CI is started by hand, AWS and Azure stubs were added to Day 6, and public dataset rows aren't stored in the repo.
- Day 6 is the heaviest day of week 2. Suggested split: 6A for the detector, config file, stubs, and benchmark; 6B for the vault, tokens, and restoring values.

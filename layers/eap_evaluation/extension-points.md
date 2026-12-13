# Evaluation: Extension Points

> Designed; the runner and its interfaces are built in 19B. The judge and the sampling layer are designed, not built.

## What you can replace or add

| Extension point | Interface | Default in this repo | Examples of what to plug in |
|---|---|---|---|
| **Case source** | `CaseSource`: read a file into cases | `guardrails` and `personal_data`, for the two synthetic sets | Your own prompts with expected outcomes; a Red Teaming attack set; incidents turned into cases |
| **Check** | `Check`: a case, its result, and what the model received in; named yes-or-no answers out | Stopped, answered, released unchanged, value hidden, values restored | A JSON schema check; required facts in the answer; a judge (designed) |
| **Target** | `Target`: build the solution's pipeline around a given model | The regulated chatbot's `parts()` with the test model | Your own solution's pipeline, built from its configs |
| **Judge** (designed) | `Judge`: a rubric, a question, and an answer in; a score and a short code out | None | A judge model through the gateway; a cloud service's evaluators; a queue for people |
| **Sample store** (designed) | `SampleStore`: put a sample; read a batch; delete by request ID | None | An access-controlled bucket in the tenant's zone, with a retention rule |

```python
class CaseSource(Protocol):
    name: str

    def cases(self, file: Path, settings: Mapping[str, object]) -> list[Case]:
        """Every case in the file, in order. Raise ValueError naming the line if one is wrong."""


class Check(Protocol):
    name: str

    def run(self, case: Case, result: Result) -> list[Outcome]:
        """One outcome per question, each with its check ID and passed or not. No text."""


class Target(Protocol):
    def build(self, model: Provider, recorder: Layers) -> Pipeline:
        """A new pipeline from the solution's configs, calling `model`, recording into `recorder`."""
```

A `Result` holds the pipeline's outcome (allowed, blocked, or failed), its reasons and findings, the reply the user gets, and the messages the test model received. Checks read it; they never send requests themselves.

## Worked example: a suite for your own data

A team wants its own support prompts in the gate: each must be answered, and none may lose an order number on the way to the model. Their file holds synthetic prompts written for the purpose, or real ones under the same access rules as the logs.

```jsonl
{"id": "orders-01", "text": "Where is order 4417-2210? It was due Monday.", "keep": ["4417-2210"]}
```

```python
class Orders:
    name = "orders"

    def cases(self, file: Path, settings: Mapping[str, object]) -> list[Case]:
        rows = [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()]
        return [Case(id=row["id"], messages=[user(row["text"])], expect=row) for row in rows]


class OrderNumberKept:
    name = "order_number_kept"

    def run(self, case: Case, result: Result) -> list[Outcome]:
        received = " ".join(message.content for message in result.received)
        return [
            Outcome(f"{case.id}/kept-{number}", value in received)
            for number, value in enumerate(case.expect["keep"], start=1)
        ]
```

Registered in code, then named in `evaluation.yaml`:

```python
run(config, target, sources={"orders": Orders()}, checks={"order_number_kept": OrderNumberKept()})
```

```yaml
    orders:
      source: orders
      file: suites/orders.jsonl
      checks: [answered, order_number_kept]
      known_failures: {}
```

The first run sets the known failures; from then on, every other check must pass. The report names `orders-01/kept-1` if a new Sanitization pattern starts hiding order numbers, without printing the prompt.

## Adding a judge (designed)

A judge is a check that calls a model. It goes through the gateway on its own route, so it has a zone and a FinOps budget, and it quotes the answer as data inside fixed delimiters. Because its scores vary, a judged suite's baseline is a score per check with a margin, set from repeated runs, not a list of known failures ([design](design.md#model-graded-evals)). A cloud service's evaluators fit here too, with the same rules: sanitized text only, and its data handling checked first.

## Replacing the runner

A team with an eval framework already, such as Inspect or promptfoo ([tooling](design.md#tooling-landscape-as-of-2026-12)), can run its suites through the solution's pipeline with a target like the one here. Keep three things from this design: a baseline committed before the run, reports without text, and configs that name registered code only.

## Rules for plug-ins

- **No text in outcomes, reports, or errors.** IDs, codes, and counts only; an error is reported by its type.
- **Checks only read.** A check never sends a request, changes the result, or calls the network, except a judge, which goes through the gateway.
- **Same answer every run** for a check used with known failures. A check that varies needs a margin and repeats instead.
- **Registered in code.** A config names a source or a check; it can't name a module, a path to code, or an address.
- **Data files follow the [data rule](../../SECURITY.md#data-rule):** synthetic, or real prompts kept under the same access rules as the logs, never committed to a public repository.

# Evaluation: Extension Points

> The runner, case sources, checks, and target are built ([runner.py](reference/src/eap_evaluation/runner.py), [cases.py](reference/src/eap_evaluation/cases.py), [checks.py](reference/src/eap_evaluation/checks.py)), with the chatbot's [target](../../solutions/regulated-chatbot/src/eap_regulated_chatbot/evaluation.py). The judge and the sampling layer are designed, not built.

## What you can replace or add

| Extension point | Interface | Default in this repo | Examples of what to plug in |
|---|---|---|---|
| **Case source** | `CaseSource`: read a file into cases | `guardrails` and `personal_data`, for the two synthetic sets | Your own prompts with expected outcomes; a Red Teaming attack set; incidents turned into cases |
| **Check** | `Check`: a case and its result in; named yes-or-no answers out | `guardrails` (stopped, or answered and unchanged), `hidden` (each value), `restored` | A JSON schema check; required facts in the answer; a judge (designed) |
| **Target** | `Target`: a new pipeline around the test model; a case as a request; the run's chain verified | The regulated chatbot's, from its configs | Your own solution's pipeline, built from its configs |
| **Judge** (designed) | `Judge`: a rubric, a question, and an answer in; a score and a short code out | None | A judge model through the gateway; a cloud service's evaluators; a queue for people |
| **Sample store** (designed) | `SampleStore`: put a sample; read a batch; delete by request ID | None | An access-controlled bucket in the tenant's zone, with a retention rule |

```python
class CaseSource(Protocol):
    name: str
    checks: tuple[str, ...]  # what its cases get unless the suite names others

    def cases(self, file: Path, settings: Mapping[str, Any]) -> list[Case]:
        """Every case in the file, in order. Raise ValueError naming the line if one is wrong."""


class Check(Protocol):
    name: str

    def ids(self, case: Case) -> list[str]:
        """The check IDs this case gets, known before it runs."""

    def run(self, case: Case, result: Result) -> list[Outcome]:
        """One outcome per ID from `ids`, in the same order. No text."""


class Target(Protocol):
    model: str  # the model name the test model reports, one the solution prices

    def pipeline(self, model: TestModel) -> Runs:
        """A new pipeline from the solution's configs, calling `model` for every route."""

    def request(self, request_id: str, case: Case) -> Context:
        """The case as the solution's backend sends a request."""

    def audit_intact(self, requests: int) -> bool:
        """After the run: the chain verifies and holds one record per request."""
```

A `Result` holds the pipeline's outcome (`allowed`, `blocked`, or `error`), the reply the user gets, the context with its findings and trace, and every message the test model received. Checks read it; they never send requests themselves. `ids` comes before the run, so a case that can't be sent still fails each of its checks by ID.

## Worked example: a suite for your own data

A team wants its own support prompts in the gate: none may lose an order number on the way to the model, as an over-eager detector could hide it. Their file holds synthetic prompts written for the purpose, or real ones under the same access rules as the logs.

```jsonl
{"id": "orders-01", "text": "Where is order 4417-2210? It was due Monday.", "keep": ["4417-2210"]}
```

```python
class Orders:
    name = "orders"
    checks = ("order_number_kept",)

    def cases(self, file: Path, settings: Mapping[str, object]) -> list[Case]:
        return [
            Case(str(row["id"]), (user(str(row["text"])),), expect=row)
            for _, row in read_lines(file)
        ]


class OrderNumberKept:
    name = "order_number_kept"

    def ids(self, case: Case) -> list[str]:
        return [f"{case.id}/kept-{n}" for n in range(1, len(case.expect["keep"]) + 1)]

    def run(self, case: Case, result: Result) -> list[Outcome]:
        received = " ".join(message.content for message in result.received)
        return [
            Outcome(id_, value in received)
            for id_, value in zip(self.ids(case), case.expect["keep"], strict=True)
        ]
```

Registered in code, then named in `evaluation.yaml`:

```python
chosen = suites(
    config, root, sources={"orders": Orders()}, checks={"order_number_kept": OrderNumberKept()}
)
runs = await run(chosen, target)
```

```yaml
    orders:
      source: orders
      file: suites/orders.jsonl
      checks: [order_number_kept]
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

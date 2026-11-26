# Guardrails: Extension Points

> Planned: the interfaces below are the design for the code on Day 10. Nothing here runs yet.

## What you can replace or add

| Extension point | Interface | Default in this repo | Examples of what to plug in |
|---|---|---|---|
| **Check** | `Check.check(parts)` returns verdicts | `rules`, `denied_topics`, `schema` | Your own rules, such as internal code names |
| **Classifier** | A `Check` that returns scores | Stub | A small prompt-injection model, hosted locally |
| **Cloud check** | A `Check` that calls a service | Stubs | AWS Bedrock Guardrails, Azure Prompt Shields, Google Cloud Model Armor |
| **Judge** | A `Check` that calls a model through the gateway | Not built | A model on its own route, asked to rate the text |
| **Actions per category** | Config: `actions` | `block` | `flag` while you watch a new check |

```python
Source = Literal["user", "document", "history", "system", "reply"]


class Part(BaseModel):
    source: Source
    text: str


class Verdict(BaseModel):
    category: str  # for example "prompt_injection"
    score: float = 1.0  # 0 to 1; rules return 1


class Check(Protocol):
    async def check(self, parts: Sequence[Part]) -> list[Verdict]: ...
```

A verdict has no matched text, on purpose: findings go to the audit log, and the matched text can be the attack itself or a harmful reply.

## Worked example: internal code names in replies

General tools don't know your project names. This check stops replies that mention them, such as `Project Bluebird`. The code will be in `reference/examples/`.

1. **Write the check**

   ```python
   class CodeNameCheck:
       def __init__(self, names: list[str]) -> None:
           self.names = [name.casefold() for name in names]

       async def check(self, parts: Sequence[Part]) -> list[Verdict]:
           replies = (part.text.casefold() for part in parts if part.source == "reply")
           if any(name in text for text in replies for name in self.names):
               return [Verdict(category="internal_name")]
           return []
   ```

2. **Choose it in the layer's config**

   ```yaml
   # guardrails.yaml
   guardrails:
     output:
       checks:
         - type: rules
         - type: code_names
           names: [Project Bluebird, Project Kestrel]
   ```

3. **Register it in code.** Config can only name checks that code has registered, so a config file can't load arbitrary code.

   ```python
   custom = {"code_names": CodeNameCheck}
   guard_input, guard_output = load_layers("guardrails.yaml", checks=custom)
   ```

4. **Test it** with a reply that names a project, one that doesn't, and a name split across two streamed pieces.

Extra settings in the config, such as `names`, are passed to the check when it is created. The window makes sure a name split across pieces is seen whole.

## Adding a classifier

1. Install the model's libraries as an optional extra, so the core never depends on them.
2. Run the model in a thread or its own process: the pipeline is async, and a model blocks it.
3. Split text over the model's input size, with an overlap. The highest score counts.
4. Return a verdict with the score for every text that scores above zero, and let the config set the threshold. Don't decide in the check.
5. Measure on your own harmless prompts before it blocks: start with `flag`.

## Adding a cloud check

Finish one of the stubs (planned in `reference/src/eap_guardrails/adapters.py`):

1. Install the provider's SDK as an optional extra.
2. Sign in with a role, managed identity, or service account. Never put keys in the config.
3. Send each source the way the service expects it: Azure takes the user prompt and documents in separate fields; AWS takes `source: INPUT` or `OUTPUT`.
4. Map the answer to verdicts (the fields are in [design.md](design.md#cloud-checks)). **An answer you don't know, or a filter that didn't run, is a block,** not an empty list.
5. Split text over the service's size limit. The strongest verdict counts.
6. Set `timeout_ms` from measured latency, and let errors reach the layer, which blocks the request.
7. Never log the request or the response: they contain the text that was checked.

## Adding a judge

1. Call the model through the gateway, on its own route, so it has a zone, a timeout, and a budget.
2. Mark the text as data in the judge's prompt, and ask for a fixed answer such as one category name. Anything else counts as a block.
3. Use a different model from the one that answers the user, so one attack doesn't fool both.
4. Call it only for what the cheaper checks are unsure about, or on samples offline.

## Rules for plug-ins

- Depend only on `eap_contracts` and this package, never on another layer's package.
- Respect the timeout; the pipeline applies the fail mode when it runs out.
- Return an empty list when nothing is found. Raise only when the check didn't work.
- Never put the checked text in a verdict, a log, or an exception message.
- Be safe for concurrent use: one check serves many requests.

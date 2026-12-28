# Guardrails: Extension Points

> The check interface, the worked example, and the classifier run. The cloud checks are stubs: they check their settings, then refuse to run, so the layer blocks.

## What you can replace or add

| Extension point | Interface | Default in this repo | Examples of what to plug in |
|---|---|---|---|
| **Check** | `Check.check(parts)` returns verdicts | `rules`, `denied_topics` (input); `rules` (output); JSON schemas by name | Your own rules, such as internal code names |
| **Classifier** | `type: classifier`, with a `Model`: `tokens(text)` and `scores(windows)` | Off; the `classifier` extra runs one pinned model | Another model pinned by hash, or your own `Model` |
| **Cloud check** | A `Check` that calls a service | Stubs | AWS Bedrock Guardrails, Azure Prompt Shields, Google Cloud Model Armor |
| **Judge** | A `Check` that calls a model through the gateway | Not built | A model on its own route, asked to rate the text |
| **Actions per category** | Config: `actions` | `block` | `flag` while you watch a new check |

```python
Source = Literal["user", "document", "history", "tool", "system", "reply", "tool_call"]


class Part(BaseModel):
    source: Source
    text: str


class Verdict(BaseModel):
    category: str  # for example "prompt_injection"
    score: float = 1.0  # 0 to 1; rules return 1
    label: str = ""  # a detail from the config, such as a topic's name; never request text


class Check(Protocol):
    async def check(self, parts: Sequence[Part]) -> list[Verdict]: ...
```

A verdict has no matched text, on purpose: findings go to the audit log, and the matched text can be the attack itself or a harmful reply.

## Worked example: internal code names in replies

General tools don't know your project names. This check stops replies that mention them, such as `Project Bluebird`. The code is in [reference/examples/code_names.py](reference/examples/code_names.py), with its [config](reference/examples/code_names.yaml); run it with `uv run layers/eap_guardrails/reference/examples/code_names.py`.

1. **Write the check**

   ```python
   class CodeNameCheck:
       def __init__(self, names: Sequence[str]) -> None:
           words = [normalize(name) for name in names]  # the rules' normalizing
           if isinstance(names, str) or not words or not all(words):
               raise ValueError("names must list the names to find")
           self._pattern = re.compile("|".join(rf"\b{re.escape(word)}\b" for word in words))

       async def check(self, parts: Sequence[Part]) -> list[Verdict]:
           replies = (normalize(part.text) for part in parts if part.source == "reply")
           if any(self._pattern.search(text) for text in replies):
               return [Verdict(category="internal_name")]  # not which name: it's internal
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

The `classifier` check already does the parts every model needs: windows with an overlap, the highest score, a thread, the sources, and a verdict without text ([classifier.py](reference/src/eap_guardrails/classifier.py)). A model only turns text into tokens, and windows of tokens into scores:

```python
class Model(Protocol):
    @property
    def window(self) -> int: ...  # text tokens per window, without special tokens

    def tokens(self, text: str) -> list[int]: ...

    def scores(self, windows: Sequence[Sequence[int]]) -> list[float]: ...  # 0 to 1 each
```

There are two ways to add one:

- **Another ONNX model with two labels:** add an entry to `PINNED`, with its repository, one commit, the SHA-256 of each file, and its labels in order. Fetch it, and name it in the config. The labels are checked against the model's own config when it loads.
- **Any other model:** write a `Model`, and register it in code as a custom check, `{"my_classifier": lambda **settings: Classifier(MyModel(), **settings)}`. The config can then name `my_classifier`; it can't name a model file or address.

Either way:

1. Install the model's libraries as an optional extra, so the core never depends on them.
2. Pin the files by hash, and never download while requests run.
3. Return scores; let the config set the threshold. Don't decide in the model.
4. Measure on your own harmless prompts before it blocks: start with `flag`.
5. Set the timeouts from measured time on your hardware, for your longest texts.

## Adding a cloud check

Finish one of the stubs in [adapters.py](reference/src/eap_guardrails/adapters.py). They already check their settings, and AWS and Google Cloud know whether they serve input or output:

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

# Sanitization & Tokenization: Extension Points

> The regex detector, the Presidio detector (an optional extra), the in-memory vault, and the worked example run today. The cloud detectors are stubs.

## What you can replace or add

| Extension point | Interface | Default in this repo | Examples of what to plug in |
|---|---|---|---|
| **Detector** | `Detector.detect(text)` returns spans | `regex` | Presidio, AWS Comprehend, AWS Bedrock Guardrails, Azure Language, your own model |
| **Vault** | `Vault.put`, `load`, `delete`; `load` is the shared `VaultReader`, which the Tool Gateway uses | In memory | Redis with KMS, HashiCorp Vault, a database |
| **Strategy per label** | Config: `per_label` | `tokenize` | `mask` for card numbers, `redact` for health details |
| **Label mapping** | One dictionary per adapter | Common labels | Your own labels, such as `EMPLOYEE_ID` |

```python
class Span(BaseModel):
    start: int  # Python string positions
    end: int
    label: str  # for example "EMAIL"
    score: float  # 0 to 1


class Detector(Protocol):
    async def detect(self, text: str) -> list[Span]: ...


class Vault(Protocol):
    async def put(self, scope: Scope, label: str, value: str) -> str: ...  # returns the token
    async def load(self, scope: Scope) -> Mapping[str, str]: ...  # token to value
    async def delete(self, scope: Scope) -> None: ...
```

## Worked example: your own employee ID

General tools don't know your identifiers. This detector finds IDs such as `EMP-123456`. The code is in [reference/examples/](reference/examples/).

1. **Write the detector**

   ```python
   import re


   class EmployeeIdDetector:
       pattern = re.compile(r"\bEMP-[0-9]{6}\b")

       async def detect(self, text: str) -> list[Span]:
           return [
               Span(start=m.start(), end=m.end(), label="EMPLOYEE_ID")
               for m in self.pattern.finditer(text)
           ]
   ```

2. **Choose it in the layer's config**

   ```yaml
   # sanitization.yaml
   sanitization:
     detectors:
       - type: regex
       - type: employee_id
   ```

3. **Register it in code.** Config can only name detectors that code has registered, so a config file can't load arbitrary code.

   ```python
   custom = {"employee_id": EmployeeIdDetector}
   sanitize, detokenize = load_layers("sanitization.yaml", detectors=custom)
   ```

4. **Test it** with text that should match, text that shouldn't, and an ID at the start and end of the text.

Extra settings in the config, such as `level: 2`, are passed to the detector when it is created. The model sees `<EMPLOYEE_ID_1>`.

## Adding a cloud detector

Finish one of the stubs in [adapters.py](reference/src/eap_sanitization/adapters.py). [presidio.py](reference/src/eap_sanitization/presidio.py) is a finished adapter to copy from: an optional extra, a label mapping, and the analyzer loaded once.

1. Install the provider's SDK as an optional extra, so the core never depends on it.
2. Sign in with a role or managed identity. Never put keys in the config.
3. Convert the result to spans (the fields are in [design.md](design.md#detectors)):
   - **Positions must be Python string positions.** Test with emoji before the match.
   - **No positions (Bedrock):** find every occurrence of the matched text, and raise if there is none.
4. Split text over the service's size limit with an overlap, so a match on the boundary isn't lost.
5. Map the service's labels to the common ones, and unknown labels to `OTHER`. Never drop them.
6. Set `timeout_ms` from measured latency, and let errors reach the layer, which blocks the request.
7. Never log the request or the response: both contain raw personal data.

## Adding a vault

Pass your own to `load_layers(..., vault=...)`.

1. Use the **whole** scope as the key, and check it on every call.
2. Return the same token for the same value, also when two requests of a session store values at the same time.
3. Encrypt the values, and expire each scope.
4. `load` runs once per reply, or once per piece of a streamed reply, so make it fast or cache it inside the vault.
5. Raise when the store is unavailable. The layer then blocks the request.

## Rules for plug-ins

- Depend only on `eap_contracts` and this package, never on another layer's package.
- Respect the layer's `timeout_ms`; the pipeline applies the fail mode on timeout.
- Return an empty list when nothing is found. Raise only when detection didn't work.
- Never log raw prompts or restored personal data, including in exception messages. Check the libraries you call too: Presidio writes words from the text at DEBUG level, so its adapter raises that logger's level.
- Don't reach the network unless the detector is a cloud one. Test it with the network blocked: libraries download things the first time they run.
- Be safe for concurrent use: one detector serves many requests.

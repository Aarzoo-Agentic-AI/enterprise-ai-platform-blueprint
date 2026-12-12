# Observability & Audit: Extension Points

> The interfaces and their defaults are built ([chain.py](reference/src/eap_observability/chain.py), [checkpoints.py](reference/src/eap_observability/checkpoints.py), [trace.py](reference/src/eap_observability/trace.py)), and so are the OpenTelemetry adapters ([otel.py](reference/src/eap_observability/otel.py)). The worked example's S3 store is a sketch, not run against AWS.

## What you can replace or add

| Extension point | Interface | Default in this repo | Examples of what to plug in |
|---|---|---|---|
| **Audit sink** | `AuditSink`: append a chained record to a day's file; sync to disk | Daily JSON-lines files, one folder per chain | A database table with an append-only role; a SIEM forwarder that sends a copy after the chain is written |
| **Checkpoint store** | `CheckpointStore`: put a signed head; read a chain's heads; list the chains | A separate local folder, as a stand-in | S3 with Object Lock in compliance mode; an Azure immutable blob container; a separate service the platform's hosts can only append to; a transparency log |
| **Signer** | `Signer`: sign bytes; verify a signature | HMAC-SHA256, key from an environment variable | An asymmetric key in AWS KMS, Azure Key Vault, Google Cloud KMS, or an HSM, so verifiers need only the public key |
| **Span exporter** | `SpanExporter`: take one request's finished spans, without waiting on the network | In memory, the most recent 10,000 | `OtelSpans` with a batching OpenTelemetry processor, then OTLP to a collector and any backend that reads OpenTelemetry |
| **Metrics** | `Metrics`: add to a counter; record a histogram value; fixed labels | In memory | `OtelMetrics`, with an OpenTelemetry meter |

```python
class AuditSink(Protocol):
    def append(self, day: str, line: bytes) -> None:
        """Append one chained record to the day's file. Raise if it wasn't written."""

    def sync(self) -> None:
        """Make what was appended safe on disk (fsync). Called at each checkpoint."""

    def close(self) -> None: ...


class CheckpointStore(Protocol):
    def put(self, checkpoint: Checkpoint) -> None:
        """Keep one signed head. Must never overwrite or delete one."""

    def heads(self, chain: str) -> list[Checkpoint]:
        """All stored heads of a chain, by sequence number."""

    def chains(self) -> list[str]:
        """The chains that have heads, so a chain whose records are gone is noticed."""


class Signer(Protocol):
    key_id: str

    def sign(self, message: bytes) -> bytes: ...

    def verify(self, message: bytes, signature: bytes) -> bool: ...


class SpanExporter(Protocol):
    def export(self, spans: Sequence[SpanRecord]) -> None:
        """Take the finished spans of one request. Must not wait on the network."""


class Metrics(Protocol):
    def add(self, name: str, value: float, labels: Mapping[str, str]) -> None: ...

    def record(self, name: str, value: float, labels: Mapping[str, str]) -> None: ...
```

`SpanRecord` holds the name, trace and span IDs, the parent, start and end in nanoseconds, the kind, whether it is an error, and the attributes the trace layer built. An exporter turns it into its own form; it never adds attributes.

`Checkpoint` holds `chain`, `seq`, `hash`, `time`, `key_id`, and `signature`. The chain writer, not the sink, computes hashes and keeps the log's health for the gate, so every sink gets the same chain and `verify` works the same for all of them. Pass a store, a signer, an exporter, or metrics to `load_layers` in code.

## Worked example: checkpoints out of the host's reach

The default checkpoint store is on the same disk as the log, so it only catches mistakes. A store the host can't change makes the checkpoints evidence. The shape, for S3 with Object Lock (built and tested only as the local stand-in in this repo; the S3 calls are a sketch, not run against AWS):

1. **Create the bucket** with Object Lock and a default retention in compliance mode, longer than the audit log's retention. Give the platform's hosts permission to put objects only, not to delete them or change retention.
2. **Write each head as its own object,** named by chain and sequence number, so a head is never overwritten:

   ```python
   class S3Checkpoints:
       def __init__(self, client: Any, bucket: str) -> None:
           self._s3, self._bucket = client, bucket

       def put(self, checkpoint: Checkpoint) -> None:
           self._s3.put_object(
               Bucket=self._bucket,
               Key=f"{checkpoint.chain}/{checkpoint.seq:012d}.json",
               Body=checkpoint.to_json(),
               IfNoneMatch="*",  # fail if the name exists, instead of adding a new version
               ChecksumAlgorithm="SHA256",  # uploads to a locked bucket need an integrity check
           )
   ```

   The bucket's default retention locks every new object; the code doesn't set it, so a host can't shorten it. Versioning, which Object Lock needs, would otherwise keep a second put with the same name as a newer version, so the conditional write makes it fail.
3. **Read the heads for `verify`** by listing the chain's prefix. Verification needs read access only, so auditors can run it without being able to write.
4. **Test it** against the same contract tests as the local store: a head is kept, a second put with the same name fails, and `verify` finds a rewritten chain.

## Sending spans and metrics to OpenTelemetry

With the extra installed (`uv sync --extra otel`) and an exporter of your choice, for example OTLP over HTTP (`opentelemetry-exporter-otlp-proto-http`, installed separately):

```python
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.metrics import get_meter
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from eap_observability import load_layers
from eap_observability.otel import OtelMetrics, OtelSpans

gate, trace, audit = load_layers(
    "observability.yaml",
    directory=".eap/audit",
    checkpoints=".eap/audit-checkpoints",
    spans=OtelSpans(BatchSpanProcessor(OTLPSpanExporter())),  # endpoint from OTEL_* variables
    metrics=OtelMetrics(get_meter("eap_observability")),  # set up a MeterProvider first
)
```

The batching processor queues spans and sends them from a background thread, so a slow collector never slows a request; when its queue is full, it drops spans. The tests use OpenTelemetry's in-memory exporter and reader, and check that marker text reaches neither.

## Adding a sink

1. Write the line exactly as given, in order. A sink that reorders or rewrites lines breaks the chain on purpose.
2. Raise if the write didn't happen. The layer counts it and marks the log unhealthy; a sink that swallows errors hides missing records.
3. Keep one chain per running copy of the service. Never let two copies append to one chain.
4. A copy sent onward (to a SIEM, for example) is for search. The chain is verified where it was written.

## Rules for plug-ins

- Depend only on `eap_contracts` and this package, never on another layer's package.
- Never add a field to the record or an attribute to a span outside the allowlist in this package. New fields are a change to the allowlist, reviewed on purpose.
- Never put text in a metric label.
- Respect the timeout; the pipeline applies the fail mode when it runs out. Exporters must queue and batch, never wait on the network in the request.
- Keep keys out of config files and out of logs.

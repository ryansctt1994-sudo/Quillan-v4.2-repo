# Phase 3A: universal inference interface

`quillan_inference` defines one versioned contract, `quillan.inference/v1`, that sits between Quillan's cognitive layer (DREAMS orchestration, council services, MCP adapters) and whatever model answers. The cognitive layer can be built and tested now, with no trained native weights, and a native, local or external model can be plugged in later without changing its callers.

```
DREAMS / council / MCP      (Phase 3B, separate workstream)
            │  InferenceRequest → InferenceResponse | InferenceError
            ▼
run_inference(backend, request)    ← validates, gates, times out, contains failures
            │
   ┌────────┼──────────────┬──────────────────────┐
Synthetic  Reference CPU   (future) native /       (future) external
(tests)    (Phase 2 model)  Ollama / llama.cpp      provider APIs
```

Importing `quillan_inference` does not import PyTorch. Only `quillan_inference.reference` needs it.

## Usage

```python
from quillan_inference import InferenceRequest, BackendRegistry, InferenceError
from quillan_inference.reference import ReferenceBackend

registry = BackendRegistry()
registry.register('native-cpu', ReferenceBackend.from_checkpoint('checkpoints/trained.pt'))
print(registry.describe())                 # identity + capabilities for every backend

try:
    r = registry.run('native-cpu', InferenceRequest('req-1', 'hello', max_new_tokens=8, timeout_s=5))
    print(r.text, r.identity.model_id, r.identity.artifact_sha256)
except InferenceError as e:
    log(e.to_dict())                       # {'schema':..., 'error': {'code','message','retryable','details'}}
```

## Contract

| Type | Purpose |
| --- | --- |
| `InferenceRequest` | `request_id`, `prompt`, `max_new_tokens`, `timeout_s`, `decoding` (`greedy` only in v1), `stop`, `schema` |
| `InferenceResponse` | `text` (continuation only), `identity`, `prompt_tokens`, `completion_tokens`, `finish_reason` (`length`/`stop`), `latency_s` |
| `ModelIdentity` | `backend`, `model_id`, `architecture`, `artifact_kind` (`trained`/`synthetic`/`external`), `artifact_sha256`, `artifact_format`, `provenance` |
| `BackendCapabilities` | context and generation limits, decoding modes, determinism, stop/streaming support, tokenizer label |
| `InferenceError` | `code` from `ErrorCode`, `message`, `retryable`, `details`; JSON-serializable |

Error codes: `invalid_request`, `context_overflow`, `unsupported`, `timeout`, `backend_unavailable`, `artifact_rejected`, `backend_failure`.

Token counts are in each backend's own units (characters for the reference model, code points for the synthetic backend). Do not compare them across backends.

## Guarantees enforced by `run_inference`

- **No silent synthetic models.** A backend whose identity is `synthetic` is refused unless the caller passes `allow_synthetic=True`.
- **No fallback.** `BackendRegistry.get` for an unknown name raises `backend_unavailable` and lists the available names. It never substitutes another backend.
- **Capability checks before any work runs.** Unsupported decoding modes or stop sequences return `unsupported`. Generation above the backend limit returns `context_overflow`.
- **Identity binding.** The response's `identity` and `request_id` must exactly match what the backend advertises, so a backend cannot relabel itself as `trained` in a single response.
- **Containment.** Raw backend exceptions, including those from `identity()` and `capabilities()`, become `backend_failure` with only the exception type in the message. Metadata of the wrong type, malformed responses, over-generation, reported usage beyond the backend's own context limit, and `finish_reason='stop'` when no stop sequence was requested are all rejected.
- **Trained claims need a hash.** A `trained` identity must carry an `artifact_sha256`. The reference adapter only grants `trained` through `from_checkpoint`, so an in-memory model can't call itself trained.
- **Deadlines.** Backends call `deadline.check()` between tokens. A result that arrives after the deadline is still reported as `timeout`.

## Writing a new backend

Implement `identity()`, `capabilities()` and `generate(request, deadline)`. Then add a test class that inherits `BackendContract` from `runtime_tests/test_inference.py` and sets `self.backend`. The shared contract tests cover response shape, determinism, zero-length output, context limits, timeouts and registry discovery.

For external providers (Phase 3B and later), use `artifact_kind='external'` and put the provider's model identifier in `model_id`. API keys belong in the environment's secret store and must never appear in `ModelIdentity` or `details`.

## Known limitations

- **Timeouts are cooperative.** A backend that blocks inside a single model call cannot be interrupted in-process. The gateway can only refuse to report its late result as success. Hard preemption needs process isolation, which is planned along with the native and external backends.
- **Decoding:** only greedy decoding is supported, and there is no streaming in v1.
- **Reference backend cost:** it recomputes the full context for every token (no KV cache). That is fine for the tiny CPU reference and not meant for throughput.
- **Provenance:** `artifact_kind='trained'` is the checkpoint's own declaration, not verified provenance. See `docs/evidence/2026-12-01-phase2-reproduction-and-checkpoints.md`. No trained Quillan weights exist in this repository.

## Tests

```sh
pip install -r requirements-runtime.txt
python -m unittest discover -s runtime_tests -v
```

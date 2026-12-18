# Replay a PydanticAI-style structured tool-call agent offline

This PydanticAI-style example uses a local stand-in and does not exercise PydanticAI itself. It runs a two-turn structured tool-call agent flow (`get_order_status`
-> `OrderStatusResult`) driven through `CassetteVCR` without any network calls,
API keys, or third-party runtime dependencies.

## Run with pytest

From the repository root:

```bash
PYTHONPATH=python/evalvcr/src pytest -p evalvcr.pytest_plugin examples/pydantic-ai-offline-vcr/ -v
```

Verify the checked-in cassette:

```bash
PYTHONPATH=python/evalvcr/src python -m evalvcr verify examples/pydantic-ai-offline-vcr/cassettes
```

Expected output summary:

```text
2 passed
evalvcr verify: 1/1 passed, 0 failed
```

## What the tests cover

- `test_pydantic_ai_strict_replay` replays [the checked-in cassette](cassettes/order-status.evalvcr.json) in strict mode and checks both the executed tool arguments and structured `OrderStatusResult`.
- `test_pydantic_ai_record_and_drift` records a synthetic cassette into a temporary directory, verifies strict offline replay, and confirms prompt changes trigger `CassetteDriftError`.

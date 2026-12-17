# Vercel AI SDK tool-calling example

Record a two-turn Vercel AI SDK `LanguageModel` (`doGenerate`) tool-call loop
using `wrapAISDKModel`, execute a local tool between turns, and replay it
strictly offline in CI with zero external API keys or network calls.

## Run strictly offline

From the repository root, after `pnpm install` and `pnpm build`:

```bash
node packages/core/dist/cli.js run examples/vercel-ai-sdk-vcr --mode strict --cassette-dir examples/vercel-ai-sdk-vcr/cassettes --no-persist
```

Verify the checked-in cassette without modifying files:

```bash
node packages/core/dist/cli.js verify examples/vercel-ai-sdk-vcr/cassettes
```

Expected output summary:

```text
evalvcr PASSED (mode=strict, threshold=0.7, ...)
Suites: 1/1 passed | Cases: 1/1 passed | Avg Score: 100.0% | Pass Rate: 100.0%

  [PASS] vercel-ai-sdk-vcr (examples/vercel-ai-sdk-vcr/agent.eval.mjs, threshold=1, avg=100.0%, ...)
    ✓ invoice-tool-turn — score 100.0% (...)
```

## Re-record the cassette locally

```bash
node packages/core/dist/cli.js run examples/vercel-ai-sdk-vcr --mode record --cassette-dir examples/vercel-ai-sdk-vcr/cassettes --no-persist
```

Changing the prompt, tool schema, or message sequence during `--mode strict`
fails with a field-level `CassetteDriftError`, while normal replay succeeds with
zero network calls.

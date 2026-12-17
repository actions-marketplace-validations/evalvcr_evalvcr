# python/evalvcr/tests/test_interop.py
# language: Python >= 3.10 | cross-language TS <-> Python Cassette v1 & Report v1 interop tests

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from evalvcr.cassette import (  # noqa: E402
    CassetteVCR,
    canonical_json,
    compute_fingerprint,
    validate_cassette_v1,
    validate_report_v1,
)
from evalvcr.normalizers import (  # noqa: E402
    apply_request_normalizers,
    iso8601_normalizer,
    unix_timestamp_normalizer,
    uuid_normalizer,
)
from evalvcr.interceptors import wrap_mcp_stdio  # noqa: E402
from evalvcr.runner import clear_registered_suites, define_eval, run_evals  # noqa: E402
from evalvcr.scorers import exact_match  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[3]
TS_SCHEMAS_JS = REPO_ROOT / "packages" / "core" / "dist" / "schemas.js"
TS_CASSETTE_JS = REPO_ROOT / "packages" / "core" / "dist" / "cassette.js"


class TestInterop(unittest.TestCase):
    def test_ts_generated_cassette_v1_replays_in_python(self) -> None:
        # Exact Cassette v1 schema with camelCase keys and MCP interaction (id=10 in TS)
        req_without_id = {
            "method": "POST",
            "target": "stdio://filesystem-mcp",
            "mcp": {
                "jsonrpc": "2.0",
                "id": 10,
                "method": "tools/call",
                "params": {"name": "read_file", "arguments": {"path": "README.md"}},
                "transport": "stdio",
            },
        }
        fp = compute_fingerprint("mcp.stdio", "filesystem-mcp", req_without_id)

        ts_cassette = {
            "schemaVersion": "evalvcr.cassette.v1",
            "id": "ts-interop-1",
            "name": "mcp-interop",
            "createdAt": "2026-12-06T00:00:00.000Z",
            "updatedAt": "2026-12-06T00:00:00.000Z",
            "runtime": {
                "language": "typescript",
                "sdkVersion": "0.1.0",
                "nodeVersion": "v24.11.0",
            },
            "scrubbing": {
                "enabled": True,
                "redactedCount": 0,
                "rulesApplied": [],
            },
            "interactions": [
                {
                    "seq": 0,
                    "kind": "mcp.stdio",
                    "provider": "filesystem-mcp",
                    "fingerprint": fp,
                    "timestamp": "2026-12-06T00:00:00.000Z",
                    "durationMs": 4.5,
                    "request": req_without_id,
                    "response": {
                        "mcp": {
                            "jsonrpc": "2.0",
                            "id": 10,
                            "result": {"content": [{"type": "text", "text": "hello from TS"}]},
                        }
                    },
                }
            ],
        }

        with tempfile.TemporaryDirectory() as tmp:
            cpath = Path(tmp) / "mcp-interop.evalvcr.json"
            cpath.write_text(json.dumps(ts_cassette, indent=2), encoding="utf-8")

            with CassetteVCR("mcp-interop", cassette_path=cpath, mode="strict") as vcr:
                # Python uses a different request_id (99), fingerprint MUST still match!
                mcp_call = wrap_mcp_stdio(
                    vcr,
                    lambda _p: self.fail("live MCP handler must not run in strict replay"),
                    provider="filesystem-mcp",
                    target="stdio://filesystem-mcp",
                )
                resp = mcp_call(
                    "tools/call",
                    {"name": "read_file", "arguments": {"path": "README.md"}},
                    request_id=99,
                )
                self.assertEqual(resp["id"], 99)
                self.assertEqual(resp["result"]["content"][0]["text"], "hello from TS")

    def test_python_generated_cassette_and_report_camelcase_schema(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clear_registered_suites()
            define_eval(
                "interop-suite",
                data=[{"name": "case-1", "input": "ping", "expected": "pong"}],
                task=lambda _inp, ctx: ctx.vcr.interact(
                    "llm.chat",
                    "openai",
                    {
                        "method": "POST",
                        "target": "https://api.openai.com/v1/chat/completions",
                        "body": {"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "ping"}]},
                        "sdk": {"adapter": "openai", "model": "gpt-4o-mini", "operation": "chat.completions.create"},
                    },
                    lambda: {
                        "response": {"status": 200, "sdk": {"text": "pong"}},
                        "usage": {"inputTokens": 5, "outputTokens": 1, "totalTokens": 6, "costUsd": 0.0001},
                    },
                )["response"]["sdk"]["text"],
                scorers=[exact_match()],
                cassette_dir=tmp,
            )
            report = run_evals(mode="record", cassette_dir=tmp)
            self.assertTrue(validate_report_v1(report).valid)
            self.assertEqual(report["schemaVersion"], "evalvcr.report.v1")
            self.assertEqual(report["runtime"]["language"], "python")
            self.assertIn("suitesTotal", report["summary"])
            self.assertIn("findingsBySeverity", report["summary"])

            cassette_file = Path(tmp) / "interop-suite--case-1.evalvcr.json"
            cassette_data = json.loads(cassette_file.read_text(encoding="utf-8"))
            self.assertTrue(validate_cassette_v1(cassette_data).valid)

            # Live TS Node parity check when Node & M1 dist/schemas.js + dist/cassette.js exist
            node_bin = shutil.which("node")
            if node_bin and TS_SCHEMAS_JS.exists() and TS_CASSETTE_JS.exists():
                payload = {
                    "z": 1.0,
                    "a": -0.0,
                    "empty": "",
                    "flag": False,
                    "undef_like": None,
                    "\uffff": 1,
                    "\U00010437": 2,
                }
                req_for_fp = {
                    "method": "POST",
                    "target": "https://api.openai.com/v1/chat/completions",
                    "headers": {"Authorization": "Bearer " + "secret_value_1234567890"},
                    "body": {"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "ping"}]},
                    "sdk": {"adapter": "openai", "model": "gpt-4o-mini", "operation": "chat.completions.create"},
                }
                py_canon = canonical_json(payload)
                py_fp = compute_fingerprint("llm.chat", "openai", req_for_fp)

                node_script = (
                    f"import {{ canonicalJson, computeFingerprint, validateCassetteV1, validateReportV1 }} "
                    f"from {json.dumps(TS_SCHEMAS_JS.as_uri())};"
                    f"import {{ VCREngine }} from {json.dumps(TS_CASSETTE_JS.as_uri())};"
                    f"import fs from 'node:fs';"
                    f"const tsCanon = canonicalJson({json.dumps(payload)});"
                    f"const tsFp = computeFingerprint('llm.chat', 'openai', {json.dumps(req_for_fp)});"
                    f"const cas = JSON.parse(fs.readFileSync({json.dumps(str(cassette_file))}, 'utf8'));"
                    f"const vc = validateCassetteV1(cas);"
                    f"const vr = validateReportV1({json.dumps(report)});"
                    f"const vcr = new VCREngine({{ name: 'interop', cassettePath: {json.dumps(str(cassette_file))}, mode: 'strict' }});"
                    f"const replayed = await vcr.interact({{ kind: 'llm.chat', provider: 'openai', request: {json.dumps(req_for_fp)}, execute: () => {{ throw new Error('no live'); }} }});"
                    f"vcr.verifyComplete();"
                    f"console.log(JSON.stringify({{ tsCanon, tsFp, vcValid: vc.valid, vrValid: vr.valid, replayedText: replayed.response.sdk.text }}));"
                )
                proc = subprocess.run(
                    [node_bin, "--input-type=module", "-e", node_script],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    check=True,
                )
                ts_res = json.loads(proc.stdout.strip())
                self.assertEqual(py_canon, ts_res["tsCanon"])
                self.assertEqual(py_fp, ts_res["tsFp"])
                self.assertTrue(ts_res["vcValid"])
                self.assertTrue(ts_res["vrValid"])
                self.assertEqual(ts_res["replayedText"], "pong")

    def test_mcp_edge_case_and_streaming_conformance_vectors(self) -> None:
        fixture_path = (
            REPO_ROOT
            / "packages"
            / "core"
            / "test"
            / "fixtures"
            / "mcp-streaming-conformance.json"
        )
        fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
        self.assertEqual(fixture["schemaVersion"], "evalvcr.conformance.v1")

        py_vectors: list[dict[str, str]] = []
        for vec in fixture["vectors"]:
            norms = []
            ncfg = vec.get("normalizers") or {}
            if ncfg.get("uuidPaths"):
                norms.append(uuid_normalizer(paths=ncfg["uuidPaths"]))
            if ncfg.get("iso8601Paths"):
                norms.append(iso8601_normalizer(paths=ncfg["iso8601Paths"]))
            if ncfg.get("unixMsPaths"):
                norms.append(
                    unix_timestamp_normalizer(paths=ncfg["unixMsPaths"], unit="milliseconds")
                )
            ctx = {"kind": vec["kind"], "provider": vec["provider"]}
            norm_a = (
                apply_request_normalizers(vec["requestA"], norms, ctx)
                if norms
                else vec["requestA"]
            )
            norm_b = (
                apply_request_normalizers(vec["requestB"], norms, ctx)
                if norms
                else vec["requestB"]
            )
            fp_a = compute_fingerprint(vec["kind"], vec["provider"], norm_a)
            fp_b = compute_fingerprint(vec["kind"], vec["provider"], norm_b)
            self.assertEqual(fp_a, fp_b, vec["id"])
            py_vectors.append(
                {
                    "id": vec["id"],
                    "canonA": canonical_json(norm_a),
                    "canonB": canonical_json(norm_b),
                    "canonResponse": canonical_json(vec["response"]),
                    "fp": fp_a,
                }
            )

            # Verify record A -> strict replay B succeeds, preserving JSON-RPC error or SSE chunks.
            with tempfile.TemporaryDirectory() as tmp:
                with CassetteVCR(
                    vec["id"],
                    cassette_dir=tmp,
                    mode="record",
                    request_normalizers=norms or None,
                ) as rec:
                    rec.interact(
                        vec["kind"],
                        vec["provider"],
                        vec["requestA"],
                        lambda r=vec["response"]: {"response": r},
                    )
                with CassetteVCR(
                    vec["id"],
                    cassette_dir=tmp,
                    mode="strict",
                    request_normalizers=norms or None,
                ) as rep:
                    hit = rep.interact(
                        vec["kind"],
                        vec["provider"],
                        vec["requestB"],
                        lambda: self.fail("unexpected live fallback on conformance vector"),
                    )
                    rep.verify_complete()
                    if "error" in (vec["response"].get("mcp") or {}):
                        self.assertEqual(
                            hit["response"]["mcp"]["error"]["code"],
                            vec["response"]["mcp"]["error"]["code"],
                        )

        node_bin = shutil.which("node")
        ts_norm_js = REPO_ROOT / "packages" / "core" / "dist" / "normalizers.js"
        if node_bin and TS_SCHEMAS_JS.exists() and ts_norm_js.exists():
            node_script = (
                "import fs from 'node:fs';"
                f"import {{ canonicalJson, computeFingerprint }} from {json.dumps(TS_SCHEMAS_JS.as_uri())};"
                f"import {{ applyRequestNormalizers, iso8601Normalizer, unixTimestampNormalizer, uuidNormalizer }} from {json.dumps(ts_norm_js.as_uri())};"
                f"const fixture = JSON.parse(fs.readFileSync({json.dumps(str(fixture_path))}, 'utf8'));"
                "const out = fixture.vectors.map((vec) => {"
                "  const norms = [];"
                "  if (vec.normalizers?.uuidPaths?.length) norms.push(uuidNormalizer({ paths: vec.normalizers.uuidPaths }));"
                "  if (vec.normalizers?.iso8601Paths?.length) norms.push(iso8601Normalizer({ paths: vec.normalizers.iso8601Paths }));"
                "  if (vec.normalizers?.unixMsPaths?.length) norms.push(unixTimestampNormalizer({ paths: vec.normalizers.unixMsPaths, unit: 'milliseconds' }));"
                "  const ctx = { kind: vec.kind, provider: vec.provider };"
                "  const na = norms.length ? applyRequestNormalizers(vec.requestA, norms, ctx) : vec.requestA;"
                "  const nb = norms.length ? applyRequestNormalizers(vec.requestB, norms, ctx) : vec.requestB;"
                "  return { id: vec.id, canonA: canonicalJson(na), canonB: canonicalJson(nb), canonResponse: canonicalJson(vec.response), fp: computeFingerprint(vec.kind, vec.provider, na) };"
                "});"
                "console.log(JSON.stringify(out));"
            )
            proc = subprocess.run(
                [node_bin, "--input-type=module", "-e", node_script],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=True,
            )
            ts_vectors = json.loads(proc.stdout.strip())
            self.assertEqual(py_vectors, ts_vectors)


if __name__ == "__main__":
    unittest.main()

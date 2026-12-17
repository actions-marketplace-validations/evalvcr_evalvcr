// Copyright (c) 2026 evalvcr contributors
// SPDX-License-Identifier: MIT
// examples/vercel-ai-sdk-vcr/agent.eval.mjs
// language: JavaScript (ESM) | runtime: Node >= 20 | runnable offline Vercel AI SDK VCR eval demo

import { defineEval, wrapAISDKModel } from "evalvcr";
import {
  latencyBudget,
  piiLeakGuard,
  secretLeakGuard,
  toolCallAccuracy,
} from "@evalvcr/scorers";

const TOOLS = [
  {
    type: "function",
    name: "lookup_invoice",
    description: "Look up invoice amount and payment status by ID",
    parameters: {
      type: "object",
      properties: { invoiceId: { type: "string" } },
      required: ["invoiceId"],
    },
  },
];

function executeLocalTool(name, args) {
  if (name === "lookup_invoice") {
    const invoices = {
      "INV-204": { invoiceId: "INV-204", amountUsd: 120, status: "paid" },
    };
    return invoices[args?.invoiceId] ?? { invoiceId: args?.invoiceId, status: "not_found" };
  }
  throw new Error(`Unexpected tool call: ${name}`);
}

// Synthetic AISDKModelLike transport used only in `--mode record`.
// During `--mode strict` / `--mode replay`, wrapAISDKModel replays recorded turns offline.
function createDemoAISDKModel() {
  return {
    provider: "vercel-ai",
    modelId: "gpt-4o-mini",
    specificationVersion: "v1",
    async doGenerate({ messages }) {
      const last = messages[messages.length - 1];
      if (last?.role === "user") {
        return {
          text: "",
          finishReason: "tool-calls",
          toolCalls: [
            {
              toolCallId: "tc-inv-1",
              toolName: "lookup_invoice",
              args: { invoiceId: "INV-204" },
            },
          ],
          usage: { inputTokens: 18, outputTokens: 14, totalTokens: 32 },
        };
      }
      if (last?.role === "tool") {
        const result = last.result ?? {};
        return {
          text: `Invoice ${result.invoiceId} ($${result.amountUsd}) is ${result.status}.`,
          finishReason: "stop",
          usage: { inputTokens: 34, outputTokens: 9, totalTokens: 43 },
        };
      }
      throw new Error(`Unexpected message role: ${String(last?.role)}`);
    },
  };
}

defineEval("vercel-ai-sdk-vcr", {
  scoreThreshold: 1,
  data: [
    {
      name: "invoice-tool-turn",
      input: { prompt: "What is the status of invoice INV-204?" },
      expected: {
        textIncludes: ["INV-204", "paid"],
        toolCalls: [{ name: "lookup_invoice", args: { invoiceId: "INV-204" } }],
      },
    },
  ],
  async task({ prompt }, ctx) {
    const model = wrapAISDKModel(createDemoAISDKModel(), ctx.vcr);
    const messages = [{ role: "user", content: prompt }];

    const step1 = await model.doGenerate({ messages, tools: TOOLS });
    const rawToolCalls = Array.isArray(step1.toolCalls) ? step1.toolCalls : [];
    const recordedToolCalls = rawToolCalls.map((tc) => ({
      name: tc.toolName,
      args: tc.args ?? {},
    }));

    const nextMessages = [
      ...messages,
      { role: "assistant", content: step1.text ?? "", toolCalls: rawToolCalls },
    ];
    for (const tc of rawToolCalls) {
      const output = executeLocalTool(tc.toolName, tc.args ?? {});
      nextMessages.push({
        role: "tool",
        toolCallId: tc.toolCallId,
        toolName: tc.toolName,
        result: output,
      });
    }

    const step2 = await model.doGenerate({ messages: nextMessages, tools: TOOLS });
    return {
      text: String(step2.text ?? ""),
      toolCalls: recordedToolCalls,
    };
  },
  scorers: [
    toolCallAccuracy(),
    secretLeakGuard(),
    piiLeakGuard(),
    latencyBudget(5000),
  ],
});

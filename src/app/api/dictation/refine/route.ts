/**
 * @fileoverview LocalFlow Refinement API Route - LLM Text Processing
 *
 * This module provides the API endpoint for text refinement using LLMs.
 * The LLM provider (groq, cerebras, ollama) is chosen per request via
 * ``refineProvider``; cloud providers use the caller's own API key (BYOK),
 * so the server never spends its operator's Groq quota on user traffic.
 *
 * POST /api/dictation/refine - Process text and return refined version
 *
 * @module app/api/dictation/refine/route
 */

import { NextRequest, NextResponse } from "next/server";
import {
  PROCESSING_MODE,
  CEREBRAS_API_KEYS,
  OUTLINE_PROMPT,
  SYSTEM_PROMPTS,
  TRANSLATION_INSTRUCTION,
  REFINE_PROVIDERS,
  RefineRequest,
  RefineResponse,
  RefinementMode,
  RefineOperation,
  RefineProvider,
  FormatTarget,
} from "./prompts";
import { refineGroq } from "./providers/groq";
import { refineOllama } from "./providers/ollama";
import { refineCerebrasWithPrompt, formatText } from "./providers/cerebras";

// ============================================
// Utilities
// ============================================

function countWords(text: string): number {
  return text.trim().split(/\s+/).filter(Boolean).length;
}

function validateRequest(data: unknown): data is RefineRequest {
  if (!data || typeof data !== "object") return false;
  const req = data as Record<string, unknown>;

  if (!req.text || typeof req.text !== "string") {
    return false;
  }

  if (req.text.length > 10000) {
    throw new Error("Text too long (max 10,000 characters)");
  }

  if (req.operation && !["dictation_refine", "text_format"].includes(req.operation as string)) {
    throw new Error("Invalid refine operation");
  }

  if (req.mode && !["developer", "concise", "professional", "raw", "outline", "cleanup"].includes(req.mode as string)) {
    throw new Error("Invalid refinement mode");
  }

  if (req.formatTarget && !["markdown", "json", "jsonl", "csv", "cleanup"].includes(req.formatTarget as string)) {
    throw new Error("Invalid format target");
  }

  if (req.processingMode && !["cloud", "networked-local", "local"].includes(req.processingMode as string)) {
    throw new Error("Invalid processing mode");
  }

  if (req.refineProvider && !REFINE_PROVIDERS.includes(req.refineProvider as RefineProvider)) {
    throw new Error(`Invalid refine provider (expected one of: ${REFINE_PROVIDERS.join(", ")})`);
  }

  for (const field of ["apiKey", "cerebrasApiKey"]) {
    if (req[field] !== undefined && typeof req[field] !== "string") {
      throw new Error(`Invalid ${field} (must be a string)`);
    }
  }

  if (req.translated !== undefined && typeof req.translated !== "boolean") {
    throw new Error("Invalid translated value (must be boolean)");
  }

  return true;
}

function requestedProcessingMode(requestedMode?: string): "cloud" | "networked-local" | "local" {
  return (requestedMode || PROCESSING_MODE) as "cloud" | "networked-local" | "local";
}

/**
 * Pick the LLM provider. An explicit ``refineProvider`` always wins; older
 * clients that don't send one keep the previous routing (outline/format on
 * Cerebras, cloud on Groq, otherwise Ollama). There is deliberately no
 * silent fallback between providers: a missing key is reported as an error
 * instead of quietly retrying against an Ollama that isn't running.
 */
function resolveProvider(
  body: RefineRequest,
  operation: RefineOperation,
  refinementMode: RefinementMode
): RefineProvider {
  if (body.refineProvider) return body.refineProvider;
  if (operation === "text_format" || refinementMode === "outline") return "cerebras";
  return requestedProcessingMode(body.processingMode) === "cloud" ? "groq" : "ollama";
}

/**
 * Cerebras keys to try: the caller's own key first. The server's keys are
 * only used for the legacy outline/format features they were provisioned
 * for, never for ordinary dictation refinement.
 */
function cerebrasKeys(body: RefineRequest, allowServerKeys: boolean): string[] {
  const keys = body.cerebrasApiKey ? [body.cerebrasApiKey] : [];
  return allowServerKeys ? [...keys, ...CEREBRAS_API_KEYS] : keys;
}

function systemPromptFor(mode: Exclude<RefinementMode, "raw">, translated: boolean): string {
  if (mode === "outline") return OUTLINE_PROMPT;
  return SYSTEM_PROMPTS[mode].replace("{TRANSLATION_HINT}", translated ? TRANSLATION_INSTRUCTION : "");
}

function userMessageFor(mode: Exclude<RefinementMode, "raw">, text: string): string {
  return mode === "outline" ? text : `Raw transcript:\n${text}\n\nCleaned text:`;
}

async function runProvider(
  provider: RefineProvider,
  body: RefineRequest,
  mode: Exclude<RefinementMode, "raw">,
  translated: boolean
): Promise<string> {
  const systemPrompt = systemPromptFor(mode, translated);
  const userMessage = userMessageFor(mode, body.text);

  switch (provider) {
    case "groq":
      return refineGroq(systemPrompt, userMessage, body.apiKey || "");
    case "cerebras":
      return refineCerebrasWithPrompt(
        userMessage,
        systemPrompt,
        `${mode} refinement`,
        cerebrasKeys(body, mode === "outline")
      );
    case "ollama":
      return refineOllama(systemPrompt, userMessage);
  }
}

// ============================================
// Route Handlers
// ============================================

export async function POST(request: NextRequest): Promise<NextResponse<RefineResponse>> {
  let processingMode = requestedProcessingMode();

  try {
    const body = await request.json();
    processingMode = requestedProcessingMode(body?.processingMode);

    if (!validateRequest(body)) {
      return NextResponse.json(
        {
          success: false,
          error: "Invalid request",
          details: "Text is required",
          processingMode,
        },
        { status: 400 }
      );
    }

    const operation: RefineOperation = body.operation || "dictation_refine";
    const refinementMode: RefinementMode = body.mode || "developer";
    const formatTarget: FormatTarget = body.formatTarget || "markdown";
    const wasTranslated = body.translated === true;

    if (operation === "text_format") {
      // Format prompts are tuned for Cerebras GPT-OSS; this path stays on it.
      const refinedText = await formatText(body.text, formatTarget, cerebrasKeys(body, true));

      return NextResponse.json({
        success: true,
        refinedText,
        originalWordCount: countWords(body.text),
        refinedWordCount: countWords(refinedText),
        processingMode,
        provider: "cerebras",
      });
    }

    if (refinementMode === "raw") {
      return NextResponse.json({
        success: true,
        refinedText: body.text,
        originalWordCount: countWords(body.text),
        refinedWordCount: countWords(body.text),
        processingMode,
      });
    }

    const provider = resolveProvider(body, operation, refinementMode);
    console.log(`[Refine] mode=${refinementMode} provider=${provider} chars=${body.text.length}`);
    const refinedText = await runProvider(provider, body, refinementMode, wasTranslated);

    return NextResponse.json({
      success: true,
      refinedText,
      originalWordCount: countWords(body.text),
      refinedWordCount: countWords(refinedText),
      processingMode,
      provider,
    });
  } catch (error) {
    console.error("[Refine] Error:", error);

    const errorMessage = error instanceof Error ? error.message : "Unknown error";

    return NextResponse.json(
      {
        success: false,
        error: "Refinement failed",
        details: errorMessage,
        processingMode,
      },
      { status: 500 }
    );
  }
}

export async function OPTIONS(): Promise<NextResponse> {
  return new NextResponse(null, {
    status: 204,
    headers: {
      "Access-Control-Allow-Origin": "*",
      "Access-Control-Allow-Methods": "POST, OPTIONS",
      "Access-Control-Allow-Headers": "Content-Type",
    },
  });
}

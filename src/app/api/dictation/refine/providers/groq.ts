/**
 * @fileoverview Groq cloud refinement provider (BYOK: the caller's own key).
 */

import { GROQ_LLM_API_BASE_URL, ZAI_LLM_MODEL } from "../prompts";

export async function refineGroq(systemPrompt: string, userMessage: string, apiKey: string): Promise<string> {
  if (!apiKey) {
    throw new Error(
      "A Groq API key is required for Groq refinement. Get one free at https://console.groq.com/keys"
    );
  }

  try {
    const response = await fetch(GROQ_LLM_API_BASE_URL, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${apiKey}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        model: ZAI_LLM_MODEL,
        messages: [
          { role: "system", content: systemPrompt },
          { role: "user", content: userMessage },
        ],
        temperature: 0.1,
        top_p: 0.9,
        max_tokens: 4000,
        stream: false,
      }),
      signal: AbortSignal.timeout(30000),
    });

    if (!response.ok) {
      const errorText = await response.text().catch(() => "Unknown error");

      if (response.status === 401) {
        throw new Error("Invalid Groq API key. Check your key at https://console.groq.com/keys");
      }
      if (response.status === 429) {
        throw new Error("Groq rate limit exceeded. Please try again later.");
      }

      throw new Error(`Groq API error (${response.status}): ${errorText}`);
    }

    const result = await response.json();
    const refinedText = result.choices?.[0]?.message?.content;

    if (!refinedText) {
      throw new Error("Empty response from Groq LLM");
    }

    return refinedText.trim();
  } catch (error) {
    if (error instanceof Error) {
      if (error.name === "AbortError" || error.message.includes("timeout")) {
        throw new Error("Groq API request timed out (30s limit)");
      }
      if (error.message.includes("fetch failed") || error.message.includes("ECONNREFUSED")) {
        throw new Error("Failed to connect to Groq API. Check your internet connection.");
      }
      throw error;
    }
    throw new Error("Unknown error during Groq refinement");
  }
}

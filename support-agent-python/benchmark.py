"""Benchmark: GPT-4o (Azure) vs Gemma 4 (LM Studio) — tokens per second."""

import asyncio
import pathlib
import time

from dotenv import load_dotenv

load_dotenv(pathlib.Path(__file__).with_name(".env"))

from agent_framework import Agent
from agent_framework.openai import OpenAIChatCompletionClient
from app.agent import create_client
import os

TEST_PROMPT = """You are a customer support assistant. A customer writes:

"Hi, I signed up for Premium on March 30 and I'm writing on April 10. I tried it for
a few days, but it is not really what I need and I have barely used the account.
Could you refund the $49.99 charge?"

Write a detailed support response addressing the refund request, explaining the policy,
and providing next steps. Be thorough."""

NUM_RUNS = 3


async def benchmark_provider(name: str, client: OpenAIChatCompletionClient) -> dict:
    agent = Agent(
        client=client,
        name=f"Bench-{name}",
        instructions="You are a helpful customer support assistant. Respond thoroughly.",
    )

    results = []
    for i in range(NUM_RUNS):
        session = agent.create_session()
        chunks = []
        token_count = 0

        start = time.perf_counter()
        first_token_time = None

        async for update in agent.run(TEST_PROMPT, session=session, stream=True):
            if getattr(update, "text", None):
                if first_token_time is None:
                    first_token_time = time.perf_counter()
                chunks.append(update.text)
                token_count += 1  # approximate: each streaming chunk ≈ 1 token

        end = time.perf_counter()
        total_time = end - start
        ttft = (first_token_time - start) if first_token_time else total_time
        full_text = "".join(chunks)
        # Better token estimate: ~4 chars per token for English
        est_tokens = len(full_text) / 4

        results.append({
            "run": i + 1,
            "total_time": total_time,
            "ttft": ttft,
            "chunks": token_count,
            "est_tokens": est_tokens,
            "tps_chunks": token_count / total_time if total_time > 0 else 0,
            "tps_est": est_tokens / total_time if total_time > 0 else 0,
            "response_len": len(full_text),
        })
        print(f"  Run {i+1}: {total_time:.2f}s | TTFT: {ttft:.2f}s | ~{est_tokens:.0f} tokens | {est_tokens/total_time:.1f} tok/s")

    avg_tps = sum(r["tps_est"] for r in results) / len(results)
    avg_ttft = sum(r["ttft"] for r in results) / len(results)
    avg_time = sum(r["total_time"] for r in results) / len(results)

    return {
        "name": name,
        "avg_tps": avg_tps,
        "avg_ttft": avg_ttft,
        "avg_time": avg_time,
        "runs": results,
    }


async def main():
    print("=" * 60)
    print("  BENCHMARK: GPT-4o (Azure) vs Gemma 4 31B (LM Studio)")
    print(f"  Prompt: refund request scenario | Runs: {NUM_RUNS} each")
    print("=" * 60)

    providers = {}

    # Azure OpenAI (GPT-4o)
    azure_endpoint = os.getenv("AZURE_OPENAI_ENDPOINT", "").strip()
    azure_key = os.getenv("AZURE_OPENAI_API_KEY", "").strip()
    azure_model = os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME", "").strip()

    if azure_endpoint and azure_key and azure_model:
        print("\n[1/2] GPT-4.1-mini (Azure OpenAI)")
        azure_client = OpenAIChatCompletionClient(
            model=azure_model,
            azure_endpoint=azure_endpoint,
            api_key=azure_key,
        )
        try:
            providers["GPT-4.1-mini (Azure)"] = await benchmark_provider("GPT-4.1-mini", azure_client)
        except Exception as e:
            print(f"  FAILED — {type(e).__name__}: {str(e)[:200]}")
            print("  Skipping Azure provider.")
    else:
        print("\n[1/2] GPT-4o-mini — SKIPPED (no Azure credentials)")

    # LM Studio (Gemma 4)
    fallback_url = os.getenv("FALLBACK_LLM_BASE_URL", "http://localhost:1234/v1").strip()
    fallback_key = os.getenv("FALLBACK_LLM_API_KEY", "lm-studio").strip()
    fallback_model = os.getenv("FALLBACK_LLM_MODEL", "google/gemma-4-31b").strip()

    if fallback_url:
        print(f"\n[2/2] Gemma 4 31B (LM Studio at {fallback_url})")
        try:
            local_client = OpenAIChatCompletionClient(
                model=fallback_model,
                base_url=fallback_url,
                api_key=fallback_key,
            )
            providers["Gemma 4 31B (Local)"] = await benchmark_provider("Gemma4", local_client)
        except Exception as e:
            print(f"  SKIPPED — LM Studio not reachable: {e}")
    else:
        print("\n[2/2] Gemma 4 — SKIPPED (no fallback URL)")

    # Results table
    print("\n" + "=" * 60)
    print("  RESULTS SUMMARY")
    print("=" * 60)
    print(f"  {'Provider':<25} {'Avg tok/s':>10} {'Avg TTFT':>10} {'Avg Total':>10}")
    print("  " + "-" * 55)

    for name, data in providers.items():
        print(f"  {name:<25} {data['avg_tps']:>9.1f} {data['avg_ttft']:>9.2f}s {data['avg_time']:>9.2f}s")

    if len(providers) == 2:
        names = list(providers.keys())
        tps_a = providers[names[0]]["avg_tps"]
        tps_b = providers[names[1]]["avg_tps"]
        if tps_b > 0:
            ratio = tps_a / tps_b
            faster = names[0] if ratio > 1 else names[1]
            print(f"\n  >> {faster} is {max(ratio, 1/ratio):.1f}x faster in tokens/sec")

    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())

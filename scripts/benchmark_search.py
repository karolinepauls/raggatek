#!/usr/bin/env python3
"""Benchmark Nevis Search API: latency, caching, concurrency, and relevance."""

from __future__ import annotations

import concurrent.futures
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from typing import Any

API_URL = os.environ.get("API_URL", "http://localhost:8000").rstrip("/")

RELEVANCE_TEST_CASES = [
    {
        "query": "NevisWealth",
        "expected_type": "client",
        "expected_match": "neviswealth.com",
        "description": "Client email domain match",
    },
    {
        "query": "Beatrice",
        "expected_type": "client",
        "expected_match": "Beatrice Business",
        "description": "Client exact first name match",
    },
    {
        "query": "corporate wealth advisory",
        "expected_type": "client",
        "expected_match": "Beatrice Business",
        "description": "Client description match",
    },
    {
        "query": "European economy Lisbon targets",
        "expected_type": "document",
        "expected_match": "Lisbon",
        "description": "Business/Economy semantic document search",
    },
    {
        "query": "software piracy and copyright hacking",
        "expected_type": "document",
        "expected_match": "pirat",
        "description": "Tech/Piracy semantic document search",
    },
    {
        "query": "football manager and Anfield stadium",
        "expected_type": "document",
        "expected_match": "Parry",
        "description": "Sports semantic document search",
    },
    {
        "query": "address proof",
        "expected_type": "document",
        "expected_match": "scam",
        "description": "Spec testcase: semantic association",
    },
    {
        "query": "election campaign and prime minister",
        "expected_type": "document",
        "expected_match": "election",
        "description": "Politics semantic document search",
    },
]


def request_search(query: str, limit: int = 10) -> tuple[float, list[dict[str, Any]]]:
    """Execute search query and return latency in ms and results list."""
    url = f"{API_URL}/search?q={urllib.parse.quote(query)}&limit={limit}"
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    start = time.perf_counter()
    with urllib.request.urlopen(req, timeout=30) as resp:
        duration_ms = (time.perf_counter() - start) * 1000.0
        data = json.loads(resp.read().decode("utf-8"))
        return duration_ms, data


def percentile(data: list[float], pct: float) -> float:
    """Calculate percentile from sorted list."""
    if not data:
        return 0.0
    k = (len(data) - 1) * (pct / 100.0)
    f = int(k)
    c = f + 1
    if c < len(data):
        return data[f] + (k - f) * (data[c] - data[f])
    return data[f]


def run_relevance_benchmark() -> None:
    print("=" * 70)
    print("1. SEARCH RELEVANCE & RETRIEVAL QUALITY BENCHMARK")
    print("=" * 70)
    print(f"{'Query':<35} | {'Type':<8} | {'Top Match':<22} | {'Score':<7} | {'Status'}")
    print("-" * 85)

    passed = 0
    for tc in RELEVANCE_TEST_CASES:
        query = tc["query"]
        expected_type = tc["expected_type"]
        expected_match = tc["expected_match"].lower()

        _, results = request_search(query, limit=5)
        if not results:
            print(f"{query:<35} | {'NONE':<8} | {'No results':<22} | {'N/A':<7} | FAIL (empty)")
            continue

        top_item = results[0]
        top_type = top_item.get("type", "")
        top_score = top_item.get("score", 0.0)

        # Evaluate match
        match_text = ""
        if top_type == "client":
            match_text = f"{top_item.get('first_name')} {top_item.get('last_name')} {top_item.get('email')} {top_item.get('description', '')}".lower()
            name_display = f"{top_item.get('first_name')} {top_item.get('last_name')}"
        else:
            match_text = f"{top_item.get('title', '')} {top_item.get('summary', '')} {top_item.get('content', '')}".lower()
            name_display = str(top_item.get("title", ""))[:22]

        type_ok = top_type == expected_type
        text_ok = expected_match in match_text

        status = "PASS" if (type_ok and text_ok) else "PARTIAL" if (type_ok or text_ok) else "FAIL"
        if status == "PASS":
            passed += 1

        print(
            f"{query:<35} | {top_type:<8} | {name_display:<22} | {top_score:<7.4f} | {status}"
        )

    print("-" * 85)
    print(f"Relevance Pass Rate: {passed}/{len(RELEVANCE_TEST_CASES)} ({passed/len(RELEVANCE_TEST_CASES)*100:.1f}%)\n")


def run_caching_latency_benchmark() -> None:
    print("=" * 70)
    print("2. COLD (UNCACHED) VS WARM (LRU CACHED) LATENCY BENCHMARK")
    print("=" * 70)
    queries = [
        f"unique benchmark query {int(time.time())}_{i}" for i in range(5)
    ]

    print(f"{'Query':<40} | {'Cold (ms)':<12} | {'Warm (ms)':<12} | {'Speedup':<8}")
    print("-" * 78)

    cold_latencies = []
    warm_latencies = []

    for q in queries:
        # Cold request (hits OpenRouter embedding)
        cold_ms, _ = request_search(q, limit=5)
        cold_latencies.append(cold_ms)

        # Warm request (hits in-process async-lru cache)
        warm_ms, _ = request_search(q, limit=5)
        warm_latencies.append(warm_ms)

        speedup = f"{cold_ms / warm_ms:.1f}x" if warm_ms > 0 else "N/A"
        print(f"{q[:38]:<40} | {cold_ms:<12.1f} | {warm_ms:<12.1f} | {speedup:<8}")

    print("-" * 78)
    avg_cold = sum(cold_latencies) / len(cold_latencies)
    avg_warm = sum(warm_latencies) / len(warm_latencies)
    overall_speedup = avg_cold / avg_warm if avg_warm > 0 else 0
    print(f"Average Cold Latency: {avg_cold:.1f} ms (dominated by upstream embedding network call)")
    print(f"Average Warm Latency: {avg_warm:.1f} ms (Qdrant vector search + PostgreSQL query)")
    print(f"Cache Speedup Factor: {overall_speedup:.1f}x faster\n")


def run_concurrency_benchmark(num_requests: int = 50, concurrency: int = 10) -> None:
    print("=" * 70)
    print(f"3. CONCURRENT LOAD BENCHMARK ({num_requests} requests, concurrency={concurrency})")
    print("=" * 70)

    test_queries = [
        "NevisWealth",
        "Beatrice",
        "utility bill",
        "address proof",
        "economic growth",
        "software security",
        "football championship",
        "digital innovation",
    ]

    query_list = [test_queries[i % len(test_queries)] for i in range(num_requests)]

    latencies: list[float] = []
    errors = 0
    start_total = time.perf_counter()

    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as executor:
        futures = [executor.submit(request_search, q, 5) for q in query_list]
        for f in concurrent.futures.as_completed(futures):
            try:
                lat, _ = f.result()
                latencies.append(lat)
            except Exception as e:
                errors += 1
                print(f"Request failed: {e}", file=sys.stderr)

    total_time = time.perf_counter() - start_total
    latencies.sort()

    rps = num_requests / total_time

    print(f"Total Requests:      {num_requests}")
    print(f"Concurrency Level:   {concurrency}")
    print(f"Total Duration:      {total_time:.2f} s")
    print(f"Throughput:          {rps:.1f} req/sec")
    print(f"Failed Requests:     {errors} ({(errors/num_requests)*100:.1f}%)")
    print("-" * 40)
    print(f"Latency Min:         {latencies[0]:.1f} ms")
    print(f"Latency Median (p50):{percentile(latencies, 50):.1f} ms")
    print(f"Latency p90:         {percentile(latencies, 90):.1f} ms")
    print(f"Latency p95:         {percentile(latencies, 95):.1f} ms")
    print(f"Latency p99:         {percentile(latencies, 99):.1f} ms")
    print(f"Latency Max:         {latencies[-1]:.1f} ms")
    print("=" * 70)


def main() -> None:
    print("\nStarting Nevis Search API Benchmark Suite...")
    print(f"Target: {API_URL}")
    run_relevance_benchmark()
    run_caching_latency_benchmark()
    run_concurrency_benchmark(num_requests=60, concurrency=10)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Seed 10,000 junk clients for load and index testing in PostgreSQL."""

from __future__ import annotations

import argparse
import asyncio
import random
import string
import sys
import time
from uuid import uuid4

from sqlalchemy import delete, func, select, text

from api import db
from api.models import Client

JUNK_DOMAIN = "junkmail.com"
FIRST_NAMES = [
    "James", "Mary", "John", "Patricia", "Robert", "Jennifer", "Michael", "Linda",
    "William", "Elizabeth", "David", "Barbara", "Richard", "Susan", "Joseph", "Jessica",
    "Thomas", "Sarah", "Charles", "Karen", "Christopher", "Nancy", "Daniel", "Lisa",
    "Matthew", "Margaret", "Anthony", "Betty", "Donald", "Sandra", "Mark", "Ashley",
    "Paul", "Dorothy", "Steven", "Kimberly", "Andrew", "Emily", "Kenneth", "Donna",
]
LAST_NAMES = [
    "Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia", "Miller", "Davis",
    "Rodriguez", "Martinez", "Hernandez", "Lopez", "Gonzalez", "Wilson", "Anderson",
    "Thomas", "Taylor", "Moore", "Jackson", "Martin", "Lee", "Perez", "Thompson",
    "White", "Harris", "Sanchez", "Clark", "Ramirez", "Lewis", "Robinson", "Walker",
]
WORDS = [
    "portfolio", "management", "equity", "derivatives", "wealth", "advisory", "tax",
    "estate", "planning", "trust", "fiduciary", "hedge", "venture", "private", "capital",
    "global", "macro", "bonds", "liquidity", "compliance", "offshore", "custody",
]


def random_string(length: int = 6) -> str:
    return "".join(random.choices(string.ascii_lowercase + string.digits, k=length))


async def count_clients() -> int:
    async with db.Session() as session:
        result = await session.execute(select(func.count(Client.priv_id)))
        return int(result.scalar() or 0)


async def seed_junk_clients(total: int = 10000, batch_size: int = 2000) -> None:
    print(f"Generating and inserting {total} junk clients...")
    start = time.perf_counter()

    canaries = [
        {
            "first_name": "Needle",
            "last_name": "Haystack",
            "email": f"needle.haystack@{JUNK_DOMAIN}",
            "description": "Canary client hidden among 10000 records for search verification.",
        },
        {
            "first_name": "Quantum",
            "last_name": "Investor",
            "email": f"quantum.investor@{JUNK_DOMAIN}",
            "description": "High frequency quantitative hedge fund advisory client.",
        },
    ]

    inserted = 0
    async with db.Session() as session:
        # First insert canary clients
        for c in canaries:
            session.add(Client(**c))
        await session.commit()
        inserted += len(canaries)

        # Batch insert randomized clients
        while inserted < total:
            current_batch = min(batch_size, total - inserted)
            clients = []
            for _ in range(current_batch):
                fn = random.choice(FIRST_NAMES)
                ln = random.choice(LAST_NAMES)
                tag = f"{random_string(4)}_{uuid4().hex[:6]}"
                email = f"{fn.lower()}.{ln.lower()}.{tag}@{JUNK_DOMAIN}"
                desc = (
                    f"{random.choice(WORDS).capitalize()} and {random.choice(WORDS)} "
                    f"consulting client focusing on {random.choice(WORDS)} strategy."
                )
                clients.append(
                    Client(
                        first_name=fn,
                        last_name=ln,
                        email=email,
                        description=desc,
                    )
                )
            session.add_all(clients)
            await session.commit()
            inserted += current_batch
            print(f"  Inserted {inserted}/{total} clients...")

    duration = time.perf_counter() - start
    total_in_db = await count_clients()
    print(f"Successfully inserted {total} junk clients in {duration:.2f}s.")
    print(f"Total clients currently in database: {total_in_db}\n")


async def cleanup_junk_clients() -> None:
    print(f"Cleaning up all clients with email domain '@{JUNK_DOMAIN}'...")
    start = time.perf_counter()
    async with db.Session() as session:
        result = await session.execute(
            delete(Client).where(Client.email.ilike(f"%@{JUNK_DOMAIN}"))
        )
        await session.commit()
        deleted = result.rowcount

    duration = time.perf_counter() - start
    total_in_db = await count_clients()
    print(f"Deleted {deleted} junk clients in {duration:.2f}s.")
    print(f"Remaining clients in database: {total_in_db}\n")


async def explain_query(query_pattern: str) -> None:
    print("=" * 70)
    print(f"EXPLAIN (ANALYZE, BUFFERS) for query: '{query_pattern}'")
    print("=" * 70)
    async with db.Session() as session:
        # Run analyze
        await session.execute(text("ANALYZE client;"))
        res = await session.execute(
            text(
                """
                EXPLAIN (ANALYZE, BUFFERS)
                SELECT email, word_similarity(:q, email) as sim
                FROM client
                WHERE email ILIKE :pat
                   OR :q <% email
                ORDER BY sim DESC
                LIMIT 10;
                """
            ),
            {"pat": f"%{query_pattern}%", "q": query_pattern},
        )
        for row in res.fetchall():
            print(" ", row[0])
    print("=" * 70 + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed or clean up 10,000 junk clients.")
    parser.add_argument(
        "--count",
        type=int,
        default=10000,
        help="Number of junk clients to seed (default: 10000)",
    )
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Clean up previously seeded junk clients",
    )
    parser.add_argument(
        "--explain",
        type=str,
        default=None,
        help="Run EXPLAIN ANALYZE on a search pattern",
    )
    args = parser.parse_args()

    if args.clean:
        asyncio.run(cleanup_junk_clients())
        return

    if args.explain:
        asyncio.run(explain_query(args.explain))
        return

    asyncio.run(seed_junk_clients(total=args.count))
    asyncio.run(explain_query("needle.haystack"))


if __name__ == "__main__":
    main()

# Are the Campaigns Working? â€” December 2026

A deterministic, evidence-first campaign budget agent for the HackerRank Orchestrate challenge.

## Run

Place the supplied challenge dataset in a `dataset/` folder in the repository root, alongside the `code/` folder.

Run from the extracted solution directory:

    python .\code\main.py

This generates output.csv and the evaluation reports and agent traces.

## Decision Policy

- Uses as_of as the historical evidence cutoff.
- Joins eligible case scopes to campaign ads and their delivery IDs.
- Uses exact-event outcome reports without summing successive snapshots.
- Distinguishes confirmed, pending, and partial-window evidence.
- Requires confirmed positive primary evidence and a passing secondary guardrail before funding.
- Enforces scope ceilings and ad/scope-specific spend limits.
- Includes available comparison and creative evidence in recommendations.

## Evaluator

Run:

    python .\evaluation\evaluate_output.py

The evaluator checks output structure, budgets, eligible scopes, campaign membership, spend caps, metrics, comparisons, and evidence references.

## Dependencies and Model Usage

Python standard library only. No external packages, model providers, model calls, tokens, or model costs are used. The decision engine is deterministic for a fixed dataset.

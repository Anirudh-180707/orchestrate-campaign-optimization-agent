# Are the Campaigns Working?
### Evidence-Driven Campaign Budget Allocation Agent | HackerRank Orchestrate — December 2026

A deterministic, evidence-first campaign budget allocation agent designed to evaluate campaign performance and make responsible funding decisions using historical evidence, performance metrics, and budget constraints.

## Project Overview

This project was developed for the **HackerRank Orchestrate December 2026** challenge, *Are the Campaigns Working?*

The agent processes campaign-related requests, evaluates available evidence, and generates structured budget allocation recommendations. Its decision-making process prioritizes verified performance data, eligibility rules, and spending limits rather than relying on assumptions.

## Key Features

- **Evidence-based decisions:** Uses historical campaign data and the `as_of` timestamp as the evidence cutoff.
- **Campaign and ad matching:** Connects eligible case scopes with campaign advertisements and delivery IDs.
- **Metric validation:** Evaluates primary performance metrics and secondary guardrails.
- **Evidence status handling:** Distinguishes confirmed, pending, and partial-window evidence.
- **Budget control:** Enforces scope ceilings and ad-specific spending limits.
- **Comparison support:** Incorporates available comparison and creative evidence into recommendations.
- **Structured output:** Generates the required CSV output and evaluation reports.
- **Deterministic execution:** Produces consistent decisions for a fixed input dataset.

## Decision Policy

The agent follows a structured decision process:

1. Uses `as_of` as the historical evidence cutoff.
2. Identifies eligible campaign scopes.
3. Matches eligible scopes with campaign ads and their delivery IDs.
4. Evaluates exact-event outcome reports without incorrectly summing successive snapshots.
5. Classifies evidence as confirmed, pending, or partial-window.
6. Requires confirmed positive primary evidence and a passing secondary guardrail before allocating funds.
7. Enforces scope ceilings and ad/scope-specific spending limits.
8. Includes available comparison and creative evidence in its recommendations.

## Evaluation Results

The solution was evaluated against 500 scored requests.

| Evaluation Metric | Result |
|---|---:|
| Scored requests | 500 |
| Output rows | 500 |
| Cases passing deterministic checks | 500 |
| Cases failing deterministic checks | 0 |
| Requests processed | 500 |
| Cases with allocations | 64 |
| Cases with no allocations | 436 |

**Deterministic validation: 500/500 cases passed.**

These results demonstrate that the generated output satisfied the evaluator's deterministic checks
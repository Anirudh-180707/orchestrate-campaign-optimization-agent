# Are the Campaigns Working?

### Evidence-Driven Campaign Budget Allocation Agent | HackerRank Orchestrate — December 2026

A deterministic, evidence-first campaign budget allocation agent designed to evaluate campaign performance and make responsible funding decisions using historical evidence, performance metrics, and budget constraints.

## 📌 Project Overview

This project was developed for the **HackerRank Orchestrate December 2026** challenge, *Are the Campaigns Working?*

The agent processes campaign-related requests, evaluates available evidence, and generates structured budget allocation recommendations. Its decision-making prioritizes verified performance data, eligibility rules, and spending limits rather than relying on assumptions.

This repository contains the runnable project, original challenge code, evaluation resources, agent traces, and official challenge documentation.

## ✨ Key Features

- **Evidence-based decisions:** Uses historical campaign data and the `as_of` timestamp as the evidence cutoff.
- **Campaign and ad matching:** Connects eligible case scopes with campaign advertisements and delivery IDs.
- **Metric validation:** Evaluates primary performance metrics and secondary guardrails.
- **Evidence status handling:** Distinguishes confirmed, pending, and partial-window evidence.
- **Budget control:** Enforces scope ceilings and ad-specific spending limits.
- **Comparison support:** Incorporates available comparison and creative evidence into recommendations.
- **Structured output:** Generates the required CSV output and evaluation reports.
- **Deterministic execution:** Produces consistent decisions for a fixed input dataset.

## ⚙️ Decision Policy

The agent follows a structured decision process:

1. Uses `as_of` as the historical evidence cutoff.
2. Identifies eligible campaign scopes.
3. Matches eligible scopes with campaign ads and their delivery IDs.
4. Evaluates exact-event outcome reports without incorrectly summing successive snapshots.
5. Classifies evidence as confirmed, pending, or partial-window.
6. Requires confirmed positive primary evidence and a passing secondary guardrail before allocating funds.
7. Enforces scope ceilings and ad/scope-specific spending limits.
8. Includes available comparison and creative evidence in its recommendations.

## 📊 Evaluation Results

The solution was evaluated against **500 scored requests**.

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

These results demonstrate that the generated output satisfied the evaluator's deterministic checks. They do not, by themselves, establish that every allocation is strategically optimal.

### Evaluation Screenshot

![Evaluation Results](screenshots/evaluation-results.png)

## 💻 Model Usage and Cost

The agent uses a deterministic decision engine implemented with Python's standard library.

| Usage Metric | Result |
|---|---:|
| Model calls | 0 |
| Total tokens | 0 |
| Estimated model cost | $0.00 |
| Average tokens per request | 0.00 |

No external model provider or LLM API is required.

### Model Usage Screenshot

![Model Usage Report](screenshots/model-usage.png)

## 🛠️ Technology Stack

| Component | Technology |
|---|---|
| Programming Language | Python |
| Libraries | Python Standard Library |
| Input/Output | CSV and JSON |
| Version Control | Git |
| Repository Hosting | GitHub |

## 📁 Project Structure

```text
orchestrate-campaign-optimization-agent/
│
├── main.py
├── README.md
├── requirements.txt
├── .gitignore
│
├── AGENTS.md
├── SUBMISSION.md
├── problem_statement.md
│
├── code/
│   ├── main.py
│   ├── README.md
│   ├── requirements.txt
│   └── evaluation/
│       ├── __init__.py
│       ├── agent_traces.jsonl
│       ├── evaluate_output.py
│       ├── evaluation.md
│       └── usage_report.md
│
├── evaluation/
│   ├── __init__.py
│   ├── agent_traces.jsonl
│   ├── evaluate_output.py
│   ├── evaluation.md
│   └── usage_report.md
│
├── examples/
│   └── sample_output.csv
│
└── screenshots/
    ├── evaluation-results.png
    └── model-usage.png
```

The root-level implementation provides a convenient way to run the project. The `code/` directory preserves the original challenge code and its associated evaluation resources.

## 🚀 How to Run

### Prerequisites

- Python 3.x
- Supplied challenge dataset

No external Python packages are required.

### 1. Clone the Repository

```bash
git clone https://github.com/Anirudh-180707/orchestrate-campaign-optimization-agent.git
cd orchestrate-campaign-optimization-agent
```

### 2. Add the Dataset

Place the supplied challenge dataset inside a folder named `dataset/`, alongside the root-level `main.py`.

### 3. Execute the Agent

```bash
python .\code\main.py
```

The agent generates the required output according to its configured input and execution workflow.

### 4. Run the Evaluator

```bash
python .\code\evaluation\evaluate_output.py
```

The evaluator checks:

- Output structure and case coverage
- Budget arithmetic
- Eligible scopes and campaign membership
- Spending limits
- Metrics and comparisons
- Evidence references

## 📦 Challenge Documentation and Resources

The repository includes the original challenge-related resources:

- `AGENTS.md` — Agent instructions.
- `SUBMISSION.md` — Submission guidance.
- `problem_statement.md` — Challenge problem statement.
- `code/` — Original challenge implementation and evaluation resources.
- `evaluation/` — Evaluation reports, usage report, and agent traces.
- `examples/sample_output.csv` — Example generated output.

These resources provide additional context about the challenge, implementation, and evaluation.

## 🎯 Project Objective

The objective is to make campaign budget allocation more accountable by connecting funding decisions to measurable evidence, eligibility requirements, performance indicators, and spending constraints.

The project demonstrates how a rule-based, evidence-first agent can process a large set of campaign requests while maintaining structured and verifiable outputs.

## 👨‍💻 Author

**Anirudh L.**

- **GitHub Profile:** [Anirudh-180707](https://github.com/Anirudh-180707)
- **Project Repository:** [orchestrate-campaign-optimization-agent](https://github.com/Anirudh-180707/orchestrate-campaign-optimization-agent)

---

*Developed as part of the HackerRank Orchestrate December 2026 challenge.*

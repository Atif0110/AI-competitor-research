"""Run with python -m scripts.benchmark_research. No network or model required."""
import json
from statistics import median
from time import perf_counter

from app.research.brief import rank, supported
from app.research.models import ResearchSection

# Synthetic examples intentionally mix paraphrases, literal matches and abstentions.
PASSAGES = [
    "Acorn publishes a weekly engineering newsletter.",
    "The Pro plan costs $24 per month.",
    "Acorn offers reimbursement within thirty days.",
    "Its worldwide workforce grew by 10% last year.",
    "Annual customer attrition reached 4% in 2024.",
    "Urban trees reduced surface temperature by 9% in the study.",
    "The application supports offline synchronization.",
    "The company reduced its network delay by 31%.",
    "The service accepts payment by bank transfer.",
    "Subscribe to our newsletter about pricing and discounts.",
]
CASES = [
    ("headcount", 4), ("refund", 3), ("monthly pricing", 2), ("churn", 5),
    ("latency", 8), ("urban heat", 6), ("bank transfer", 9), ("offline synchronization", 7),
    ("engineering newsletter", 1), ("Pro plan", 2), ("customer attrition", 5),
    ("airport parking", None), ("discounts", None), ("satellite orbit", None), ("Maple pricing", None),
]
CLAIMS = [
    ("The Pro plan costs $24 per month [S2]", True),
    ("Acorn offers reimbursement within thirty days [S3]", True),
    ("Urban trees reduced surface temperature by 9% [S6]", True),
    ("The workforce grew by 10% [S4]", True),
    ("The Pro plan costs $42 [S2]", False),
    ("The Pro plan costs €24 [S2]", False),
    ("The workforce declined by 10% [S4]", False),
    ("The workforce grew by 4% [S4] [S5]", False),
    ("Acorn does not offer reimbursement [S3]", False),
    ("The service accepts bank transfer [S17]", False),
    ("Urban trees reduced surface temperature by 9% [S6]\nAdditional detail.", False),
]


def evaluate(rounds=15):
    evidence = {f"S{i}": text for i, text in enumerate(PASSAGES, 1)}
    sections = [ResearchSection(source_ref=k, content=v) for k, v in evidence.items()]
    result = {"retrieval_cases": len(CASES), "claim_cases": len(CLAIMS)}
    for hybrid, name in ((False, "lexical"), (True, "hybrid")):
        times = []
        for _ in range(rounds):
            correct = 0
            for question, expected in CASES:
                start = perf_counter()
                hits = rank(question, sections, limit=1, hybrid=hybrid)
                times.append((perf_counter() - start) * 1000)
                correct += (hits[0].ref == f"S{expected}") if hits else expected is None
        result[name] = {"correct": correct, "median_ms": round(median(times), 3),
                        "p95_ms": round(sorted(times)[int(.95 * len(times))], 3)}
    result["claim_checks_correct"] = sum(supported(text, evidence) == expected for text, expected in CLAIMS)
    return result


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))

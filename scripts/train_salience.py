"""Train and check a small pairwise logistic ranker on AllenAI SciTLDR-A."""
import argparse
import json
import math
import random
from pathlib import Path

from app.research.salience import WEIGHTS, features


def load(path):
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        sentences = row["source"]
        vectors = [features(row.get("title") or "", s, i, len(sentences))
                   for i, s in enumerate(sentences)]
        records.append((row["paper_id"], vectors, row["source_labels"]))
    return records


def train(records):
    pairs = []
    for _, vectors, labels in records:
        for best, label in zip(vectors, labels, strict=True):
            if label:
                for other, y in zip(vectors, labels, strict=True):
                    if not y:
                        pairs.append([a - b for a, b in zip(best, other)])
    rng = random.Random(42)
    weights = [0.] * len(pairs[0])
    for epoch in range(20):
        rng.shuffle(pairs)
        rate = 0.05 / (1 + epoch)
        for delta in pairs:
            score = sum(w * x for w, x in zip(weights, delta))
            residual = 1 / (1 + math.exp(score))
            weights = [w + rate * (residual * x - 0.001 * w) for w, x in zip(weights, delta)]
    return [round(w, 7) for w in weights]


def evaluate(records, weights):
    first = selected = 0
    for _, vectors, labels in records:
        scores = [sum(w * x for w, x in zip(weights, v)) for v in vectors]
        first += labels[0]
        selected += labels[scores.index(max(scores))]
    print(f"Of {len(records)} abstracts, first sentence matched {first}, ranker matched {selected}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--output", type=Path, default=WEIGHTS)
    args = parser.parse_args()
    training = load(args.directory / "train.jsonl")
    held_out = load(args.directory / "test.jsonl")
    assert not {r[0] for r in training} & {r[0] for r in held_out}
    model = train(training)
    args.output.write_text(json.dumps({
        "dataset": "AllenAI SciTLDR-A", "training_rows": len(training), "weights": model,
    }, indent=2) + "\n")
    evaluate(held_out, model)

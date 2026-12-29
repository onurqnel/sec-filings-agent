"""
Tests for the question split saved in evals/sets/split.json.
The split was saved to a file, and these tests check that file.
What we check:
1. Every question appears exactly once, so no question is in both splits.
2. Each split holds the expected number of questions of each Question type.
3. No question has changed its split or its Question type since the split was made.
"""

import hashlib
import json
from collections import Counter
from pathlib import Path

SPLIT = Path(__file__).parents[1] / "evals" / "sets" / "split.json"

# If this stops matching, the split changed: restore split.json, don't edit this line.
EXPECTED_FINGERPRINT = (
    "cfcbbb827513e165ee8ee37b2c6e50096ea502e3cef6b524631422f05a599a7c"
)


def test_split_is_fixed():  # AC-7
    # Setup: read the saved split; each question has an id, a split and a type.
    questions = json.loads(SPLIT.read_text())["questions"]
    # Run: collect the ids, and count the questions per (split, type) pair.
    ids = [q["id"] for q in questions]
    counts = Counter((q["split"], q["question_type"]) for q in questions)
    # Check: 150 ids and no duplicates, so every question appears exactly once.
    assert len(ids) == 150
    assert len(set(ids)) == 150  # a set drops duplicates
    # Check: each type has 50 questions, and Tuning takes about a third of each.
    assert counts == {
        ("tuning", "metrics-generated"): 17,  # a third of 50, rounded up
        ("tuning", "domain-relevant"): 17,  # a third of 50, rounded up
        ("tuning", "novel-generated"): 16,  # rounded down, so Tuning totals 50
        ("held-out", "metrics-generated"): 33,  # 50 - 17
        ("held-out", "domain-relevant"): 33,  # 50 - 17
        ("held-out", "novel-generated"): 34,  # 50 - 16, so Held-out totals 100
    }


def test_no_question_moved():  # AC-7, identical on every run
    # Setup: read the questions from the saved split.
    file_text = SPLIT.read_text()
    split_data = json.loads(file_text)  # turns the JSON text into a dict
    questions = split_data["questions"]

    # Write each question as one line: "financebench_id_00005 held-out domain-relevant".
    lines = []
    for question in questions:
        question_id = question["id"]
        split = question["split"]
        question_type = question["question_type"]
        lines.append(f"{question_id} {split} {question_type}")
    lines.sort()  # so the questions' order in the file doesn't matter
    all_lines = "\n".join(lines)  # one text, with one question per line

    # Run: compute the fingerprint of that text.
    all_bytes = all_lines.encode()  # sha256 reads bytes, not text
    result = hashlib.sha256(all_bytes)
    fingerprint = result.hexdigest()

    # Check: it's still the fingerprint of the split we made.
    assert fingerprint == EXPECTED_FINGERPRINT

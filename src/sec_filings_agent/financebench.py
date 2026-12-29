"""
Loads FinanceBench's questions and PDFs.
Every file comes from one fixed FinanceBench commit, the pin.
The lock holds the pin and the sha256 fingerprint of each file we use.
A download is checked against its fingerprint first, and only then saved in data/.
After that the file is read from data/ and checked again.
"""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

REPO_URL = "https://raw.githubusercontent.com/patronus-ai/financebench"
ROOT = Path(__file__).resolve().parents[2]  # the repo root
LOCK = ROOT / "corpus" / "financebench.lock"  # the pin and each file's fingerprint
DATA = ROOT / "data" / "financebench"  # downloaded files


def _fetch(path: str) -> Path:
    """Returns the local copy of a FinanceBench file, checked against the lock."""
    # 1. Read the lock: it holds the pinned commit and each file's fingerprint.
    lock = json.loads(LOCK.read_text())
    if path not in lock["files"]:
        message = f"{path} is not in {LOCK.name}: add its fingerprint there first"
        raise ValueError(message)
    expected_fingerprint = lock["files"][path]
    saved_file = DATA / path  # where the file is, or will be, on disk

    # 2. Download the file from the pinned commit if it isn't in data/ yet.
    if not saved_file.exists():
        url = f"{REPO_URL}/{lock['commit']}/{quote(path)}"
        # "with ... as" closes the connection when the indented block ends.
        with urlopen(url, timeout=60) as response:  # give up after 60 s of silence
            content = response.read()
        # Check the download before saving it, so a wrong file never reaches the disk.
        result = hashlib.sha256(content)
        download_fingerprint = result.hexdigest()
        if download_fingerprint != expected_fingerprint:
            message = f"{url} does not match {LOCK.name}: nothing was saved, run again"
            raise ValueError(message)
        # Make the folder the file goes in, unless it's already there.
        folder = saved_file.parent
        folder.mkdir(parents=True, exist_ok=True)
        # Write under a temporary name, so a half-written file never has the real name.
        temporary_file = folder / f"{saved_file.name}.tmp"
        temporary_file.write_bytes(content)
        # The file is complete now, so give it its real name.
        temporary_file.replace(saved_file)

    # 3. Compute the file's fingerprint (its sha256), reading the file as bytes.
    with saved_file.open("rb") as file_handle:
        result = hashlib.file_digest(file_handle, "sha256")
        fingerprint = result.hexdigest()

    # 4. Check it against the lock, in case the file changed after it was saved.
    if fingerprint != expected_fingerprint:
        message = f"{saved_file} does not match {LOCK.name}: delete it and rerun"
        raise ValueError(message)
    return saved_file


QUESTIONS = "data/financebench_open_source.jsonl"


@dataclass(frozen=True)
class Question:
    """One FinanceBench question, with our own field names."""

    id: str
    question_type: str
    question: str
    gold_answer: str  # FinanceBench's reference answer
    justification: str  # why the Gold answer is right
    gold_filing: str  # the Filing the question is about
    evidence_pages: tuple[int, ...]  # Pages holding the evidence, counted from 1


def _make_question(raw: dict) -> Question:
    """Turns one line of FinanceBench's question file into a Question."""
    pages = [evidence["evidence_page_num"] + 1 for evidence in raw["evidence"]]
    return Question(
        id=raw["financebench_id"],
        question_type=raw["question_type"],
        question=raw["question"],
        gold_answer=raw["answer"],
        justification=raw["justification"],
        gold_filing=raw["doc_name"],
        evidence_pages=tuple(pages),
    )


def get_questions() -> list[Question]:
    """Returns every FinanceBench question."""
    lines = _fetch(QUESTIONS).read_text().splitlines()  # one question per line
    return [_make_question(json.loads(line)) for line in lines]


def get_pdf(filing_id: str) -> Path:
    """Returns the path of a Filing's PDF"""
    return _fetch(f"pdfs/{filing_id}.pdf")

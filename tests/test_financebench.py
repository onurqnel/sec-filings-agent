"""
Tests for the FinanceBench loader (src/sec_filings_agent/financebench.py).
The loader downloads each file once and keeps it on disk, in the cache.
The lock lists the files we use, each with its fingerprint (its sha256).
The tests use made-up files in a temporary folder, and never the internet.
What we check:
1. Page numbers come out counted from 1, not from 0.
2. A cached file that matches the lock is simply read from disk.
3. A cached file that doesn't match the lock stops the loader with an error.
4. A download that matches the lock is saved.
5. A download that doesn't match the lock stops the loader and saves nothing.
6. A web page that arrives in place of a PDF stops the loader and saves nothing.
7. A file that isn't in the lock is never downloaded.
"""

import hashlib
import io
import json

import pytest

from sec_filings_agent import financebench

FILING = "ACME_2022_10K"  # a made-up Filing name
PDF_PATH = f"pdfs/{FILING}.pdf"  # where the loader looks for its PDF

# A made-up question in FinanceBench's format (real data can't be committed).
# FinanceBench counts pages from 0, so its page 0 is the PDF's first page.
RAW_QUESTION = {
    "financebench_id": "financebench_id_00001",
    "question_type": "metrics-generated",
    "question": "What was Acme's FY2022 revenue?",
    "answer": "$1.0 billion",
    "justification": "",
    "doc_name": FILING,
    "evidence": [{"evidence_page_num": 0}, {"evidence_page_num": 41}],
}


def fake_lock(tmp_path, monkeypatch, expected_files):
    """
    Writes a made-up lock, and points the loader at it and at an empty cache.
    expected_files  each file's path, and the content the lock expects it to have
    """
    # 1. Work out each file's fingerprint, because the lock holds only fingerprints.
    fingerprints = {}
    for path, content in expected_files.items():
        result = hashlib.sha256(content)
        fingerprints[path] = result.hexdigest()
    # 2. Write the lock.
    lock_data = {"commit": "dummy", "files": fingerprints}
    lock = tmp_path / "financebench.lock"
    lock.write_text(json.dumps(lock_data))
    # 3. Make the loader use our lock and cache folder instead of the real ones.
    monkeypatch.setattr(financebench, "LOCK", lock)
    monkeypatch.setattr(financebench, "DATA", tmp_path / "data")  # doesn't exist yet


def fake_cached_file(tmp_path, path, content):
    """Saves a made-up file in the cache, as if the loader had downloaded it before."""
    cached_file = tmp_path / "data" / path
    cached_file.parent.mkdir(parents=True)  # make the folders the file goes in
    cached_file.write_bytes(content)


def fake_download(monkeypatch, content):
    """
    Replaces the real download with one that always returns the given content.
    Returns the list of addresses the loader asks for, which fills up as it runs.
    """
    asked_urls = []

    # The loader calls this instead of urlopen, so nothing goes to the internet.
    # It's defined in here so that it can use content and asked_urls.
    def fake_urlopen(url, timeout):
        asked_urls.append(url)
        # BytesIO wraps the bytes so the loader can read them like a real download.
        return io.BytesIO(content)

    monkeypatch.setattr(financebench, "urlopen", fake_urlopen)
    return asked_urls


# Tests. A b before a text, as in b"%PDF-", makes it bytes, which is what files hold.
# Every real PDF starts with %PDF-, so our made-up ones do too.


def test_pages_start_at_1(tmp_path, monkeypatch):  # AC-6, page basis
    # Setup: the cached question file holds our one made-up question, on one line.
    question_line = json.dumps(RAW_QUESTION) + "\n"
    question_file = question_line.encode()  # turns the text into bytes
    fake_lock(tmp_path, monkeypatch, {financebench.QUESTIONS: question_file})
    fake_cached_file(tmp_path, financebench.QUESTIONS, question_file)
    # Run: load the questions.
    questions = financebench.get_questions()
    # Check: FinanceBench's pages 0 and 41 become our Pages 1 and 42.
    assert len(questions) == 1
    question = questions[0]
    assert question.evidence_pages == (1, 42)
    assert question.gold_filing == FILING


def test_cached_file_is_used(tmp_path, monkeypatch):
    # Setup: the cached PDF is the one the lock expects.
    content = b"%PDF- made-up content"
    fake_lock(tmp_path, monkeypatch, {PDF_PATH: content})
    fake_cached_file(tmp_path, PDF_PATH, content)
    # Run: ask for the PDF. The download isn't faked, because it shouldn't be needed.
    pdf_file = financebench.get_pdf(FILING)
    # Check: we get the cached file back.
    assert pdf_file.read_bytes() == content


def test_changed_file_fails(tmp_path, monkeypatch):
    # Setup: the lock expects "original", but the cached PDF says "changed".
    original = b"%PDF- original"
    changed = b"%PDF- changed"
    fake_lock(tmp_path, monkeypatch, {PDF_PATH: original})
    fake_cached_file(tmp_path, PDF_PATH, changed)
    # Run and check: the loader stops with an error that names the file.
    # pytest.raises passes only if the line inside it fails with that error.
    with pytest.raises(ValueError, match=FILING):
        financebench.get_pdf(FILING)


def test_right_download_is_saved(tmp_path, monkeypatch):
    # Setup: the download returns the PDF the lock expects.
    content = b"%PDF- made-up content"
    fake_lock(tmp_path, monkeypatch, {PDF_PATH: content})
    asked_urls = fake_download(monkeypatch, content)
    # Run: ask for the PDF, which isn't on disk yet.
    saved_file = financebench.get_pdf(FILING)
    # Check: it was asked for once, from the commit in the lock ("dummy"), and saved.
    repo_url = "https://raw.githubusercontent.com/patronus-ai/financebench"
    assert asked_urls == [f"{repo_url}/dummy/pdfs/ACME_2022_10K.pdf"]
    assert saved_file.read_bytes() == content


def test_wrong_download_saves_nothing(tmp_path, monkeypatch):
    # Setup: the lock expects "original", but the download returns "changed".
    original = b"%PDF- original"
    changed = b"%PDF- changed"
    fake_lock(tmp_path, monkeypatch, {PDF_PATH: original})
    fake_download(monkeypatch, changed)
    # Run and check: the loader stops with an error that names the file.
    with pytest.raises(ValueError, match=FILING):
        financebench.get_pdf(FILING)
    # Check: nothing was written, not even the folder.
    assert not (tmp_path / "data").exists()


def test_web_page_saves_nothing(tmp_path, monkeypatch):
    # Setup: the lock expects a PDF, but the download returns a web page.
    original = b"%PDF- original"
    web_page = b"<html>Please log in</html>"
    fake_lock(tmp_path, monkeypatch, {PDF_PATH: original})
    fake_download(monkeypatch, web_page)
    # Run and check: the loader stops with an error that names the file.
    with pytest.raises(ValueError, match=FILING):
        financebench.get_pdf(FILING)
    # Check: nothing was written, not even the folder.
    assert not (tmp_path / "data").exists()


def test_unknown_file_is_not_downloaded(tmp_path, monkeypatch):
    # Setup: the lock knows no files at all.
    fake_lock(tmp_path, monkeypatch, {})
    asked_urls = fake_download(monkeypatch, b"%PDF- made-up")
    # Run and check: the loader stops with an error that names the file.
    with pytest.raises(ValueError, match=FILING):
        financebench.get_pdf(FILING)
    # Check: the loader never asked for the file.
    assert asked_urls == []

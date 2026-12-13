"""Clean real (or any) labelled turns before training.

Takes raw .jsonl files in the schema of app/schema.py and writes
<out>/train.jsonl, val.jsonl, test.jsonl (the exact input of scripts/train.py)
plus <out>/report.json that counts what was removed and why.

  python scripts/clean_data.py --input data/raw/*.jsonl --out data/clean

Steps, in order:
  1. validate   drop rows with missing fields, unknown emotion or bad types
  2. normalise  Unicode NFC, remove invisible characters, collapse spaces
  3. mask PII   emails, URLs and phone/long numbers become <EMAIL> <URL> <NUMBER>
  4. filter     drop empty, too short, too long or garbled (mostly non-letters) text
  5. dedupe     same text + same signals + same label kept once; same text + same
                signals with different labels is ambiguous, so every copy is dropped
  6. split      by call_id (a call never sits in two sets), then remove from
                val/test any input that also appears in train (no leakage)
"""
import argparse
import glob
import hashlib
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.emotions import EMOTIONS  # noqa: E402

REQUIRED = ("call_id", "text", "emotion")
MIN_LETTERS = 2        # shorter than this carries no emotion signal
MAX_CHARS = 2000       # same limit as the API (app/service.py)
MIN_LETTER_RATIO = 0.5  # share of letters among non-space characters

_INVISIBLE = re.compile("[​-‏‪-‮⁠﻿ـ]")  # zero-width, bidi marks, tatweel
_SPACES = re.compile(r"\s+")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_URL = re.compile(r"(?:https?://|www\.)\S+")
_NUMBER = re.compile(r"\+?\d(?:[\d\s().-]{5,}\d)")  # phone numbers, card numbers, ids (7+ digits)
_PLACEHOLDER = re.compile(r"<(?:EMAIL|URL|NUMBER)>")


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = _INVISIBLE.sub("", text)
    return _SPACES.sub(" ", text).strip()


def mask_pii(text: str) -> str:
    text = _EMAIL.sub("<EMAIL>", text)
    text = _URL.sub("<URL>", text)
    return _NUMBER.sub("<NUMBER>", text)


def reject_reason(text: str) -> str | None:
    """Why this (normalised, masked) text is unusable, or None if it is fine."""
    if not text:
        return "empty_text"
    if len(text) > MAX_CHARS:
        return "too_long"
    visible = [c for c in _PLACEHOLDER.sub("", text) if not c.isspace()]
    letters = sum(c.isalpha() for c in visible)
    if letters < MIN_LETTERS:
        return "too_short"
    if letters / len(visible) < MIN_LETTER_RATIO:
        return "garbled"
    return None


def input_key(r: dict) -> tuple:
    """What the model actually sees: the text and the signals (fails capped at 3, as in train.py)."""
    return (r["text"].casefold(), min(r["slot_failures"], 3), r["barge_in"])


def clean_rows(rows: list[dict]) -> tuple[list[dict], Counter]:
    """Steps 1-5. Returns the kept rows and a counter of removals by reason."""
    dropped: Counter = Counter()
    kept = []
    for r in rows:
        if not all(isinstance(r.get(k), str) and r[k].strip() for k in REQUIRED):
            dropped["missing_field"] += 1
            continue
        if r["emotion"] not in EMOTIONS:
            dropped["unknown_emotion"] += 1
            continue
        try:
            fails = int(r.get("slot_failures", 0))
        except (TypeError, ValueError):
            dropped["bad_slot_failures"] += 1
            continue
        text = mask_pii(normalise(r["text"]))
        why = reject_reason(text)
        if why:
            dropped[why] += 1
            continue
        kept.append({**r, "text": text, "slot_failures": max(fails, 0),
                     "barge_in": bool(r.get("barge_in", False))})

    # The model reads text + signals (see train.to_input), so "same input" = same text AND same
    # signals. The same words with other signals can legitimately mean another emotion.
    labels_by_key: dict[tuple, set[str]] = {}
    for r in kept:
        labels_by_key.setdefault(input_key(r), set()).add(r["emotion"])
    out, seen = [], set()
    for r in kept:
        key = input_key(r)
        if len(labels_by_key[key]) > 1:
            dropped["conflicting_labels"] += 1
        elif key in seen:
            dropped["duplicate"] += 1
        else:
            seen.add(key)
            out.append(r)
    return out, dropped


def split_by_call(rows: list[dict], val: float = 0.1, test: float = 0.1) -> dict[str, list[dict]]:
    """Deterministic split: the call_id decides the set, so a call is never cut in two."""
    def bucket(call_id: str) -> float:
        return int(hashlib.sha256(call_id.encode("utf-8")).hexdigest(), 16) % 10_000 / 10_000

    sets: dict[str, list[dict]] = {"train": [], "val": [], "test": []}
    for r in rows:
        b = bucket(r["call_id"])
        sets["test" if b < test else "val" if b < test + val else "train"].append(r)
    return sets


def remove_leakage(sets: dict[str, list[dict]]) -> int:
    """Drop from val/test any input (text + signals) that is also in train. Returns how many."""
    train_keys = {input_key(r) for r in sets["train"]}
    removed = 0
    for name in ("val", "test"):
        kept = [r for r in sets[name] if input_key(r) not in train_keys]
        removed += len(sets[name]) - len(kept)
        sets[name] = kept
    return removed


def read_jsonl(paths: list[str]) -> tuple[list[dict], int]:
    rows, bad_json = [], 0
    for p in paths:
        with open(p, encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    bad_json += 1
                    continue
                if isinstance(obj, dict):
                    rows.append(obj)
                else:
                    bad_json += 1
    return rows, bad_json


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", nargs="+", required=True, help="raw .jsonl files (globs allowed)")
    ap.add_argument("--out", default="data/clean")
    ap.add_argument("--val", type=float, default=0.1)
    ap.add_argument("--test", type=float, default=0.1)
    a = ap.parse_args()

    paths = sorted({p for pattern in a.input for p in glob.glob(pattern)})
    if not paths:
        sys.exit("no input file found")
    rows, bad_json = read_jsonl(paths)
    cleaned, dropped = clean_rows(rows)
    if bad_json:
        dropped["bad_json"] = bad_json
    sets = split_by_call(cleaned, a.val, a.test)
    leaked = remove_leakage(sets)
    if leaked:
        dropped["leakage_train_text"] = leaked

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, part in sets.items():
        with open(out / f"{name}.jsonl", "w", encoding="utf-8") as f:
            for r in part:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    report = {
        "input_files": paths,
        "rows_in": len(rows) + bad_json,
        "rows_out": sum(len(p) for p in sets.values()),
        "dropped": dict(dropped),
        "sizes": {k: len(v) for k, v in sets.items()},
        "emotions": {k: dict(Counter(r["emotion"] for r in v)) for k, v in sets.items()},
    }
    (out / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import clean_data as cd  # noqa: E402


def row(text, emotion="neutral", call_id="c1", **kw):
    return {"call_id": call_id, "text": text, "emotion": emotion, **kw}


def test_normalise_collapses_spaces_and_invisible_chars():
    assert cd.normalise("  hello​   world \n") == "hello world"


def test_mask_pii():
    out = cd.mask_pii("mail me at john.doe@mail.com or call +33 6 12 34 56 78, see https://x.io/a")
    assert "john" not in out and "12 34" not in out and "x.io" not in out
    assert "<EMAIL>" in out and "<NUMBER>" in out and "<URL>" in out


def test_short_times_and_numbers_are_kept():
    assert cd.mask_pii("table for 4 at 20h30") == "table for 4 at 20h30"


def test_reject_reasons():
    assert cd.reject_reason("") == "empty_text"
    assert cd.reject_reason("a") == "too_short"
    assert cd.reject_reason("?? !! 12 34 ..") == "too_short"
    assert cd.reject_reason("ok ?!?!?!?!?!") == "garbled"
    assert cd.reject_reason("x" * 2001) == "too_long"
    assert cd.reject_reason("شكرا جزيلا") is None


def test_clean_rows_drops_bad_rows_and_counts_them():
    rows = [
        row("Thank you so much", "satisfied"),
        {"call_id": "c1", "text": "no label"},                  # missing field
        row("I am happy", "joyful"),                             # unknown emotion
        row("hmm", slot_failures="abc"),                         # bad slot_failures
        row("   "),                                              # blank text (missing field)
        row("12345 6789"),                                       # masked, nothing left
    ]
    kept, dropped = cd.clean_rows(rows)
    assert [r["text"] for r in kept] == ["Thank you so much"]
    assert dropped["missing_field"] == 2
    assert dropped["unknown_emotion"] == 1
    assert dropped["bad_slot_failures"] == 1
    assert dropped["too_short"] == 1


def test_duplicates_removed_and_conflicts_dropped():
    rows = [
        row("Je suis content", "satisfied", "c1"),
        row("  je suis   CONTENT ", "satisfied", "c2"),        # duplicate after normalising
        row("Whatever", "neutral", "c3"),
        row("whatever", "angry", "c4"),                          # same text, different label
    ]
    kept, dropped = cd.clean_rows(rows)
    assert len(kept) == 1 and kept[0]["emotion"] == "satisfied"
    assert dropped["duplicate"] == 1
    assert dropped["conflicting_labels"] == 2


def test_defaults_for_signals():
    kept, _ = cd.clean_rows([row("Hello there", slot_failures=-3)])
    assert kept[0]["slot_failures"] == 0 and kept[0]["barge_in"] is False


def test_split_keeps_a_call_in_one_set():
    rows = [row(f"text number {i}", call_id=f"call-{i // 5}") for i in range(500)]
    sets = cd.split_by_call(rows)
    where = {}
    for name, part in sets.items():
        for r in part:
            assert where.setdefault(r["call_id"], name) == name
    assert sum(len(p) for p in sets.values()) == 500
    assert all(len(p) > 0 for p in sets.values())


def test_remove_leakage():
    def r(text):
        return row(text, slot_failures=0, barge_in=False)

    sets = {"train": [r("same words")], "val": [r("Same words"), r("new words")], "test": []}
    assert cd.remove_leakage(sets) == 1
    assert [x["text"] for x in sets["val"]] == ["new words"]


def test_same_words_with_other_signals_are_not_duplicates():
    rows = [row("Again?", "neutral", "c1", slot_failures=0),
            row("Again?", "frustrated", "c2", slot_failures=2, barge_in=True)]
    kept, dropped = cd.clean_rows(rows)
    assert len(kept) == 2 and not dropped

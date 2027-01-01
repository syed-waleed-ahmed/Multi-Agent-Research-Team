"""Tests for the shared word and sentence handling."""

from __future__ import annotations

import pytest

from research_team.text import sentences, words


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("One is fast. Two is small.", ["One is fast.", "Two is small."]),
        ('He said "wait." Then he left.', ['He said "wait."', "Then he left."]),
        ("It is slow (see below.) Use it.", ["It is slow (see below.)", "Use it."]),
        ("Use a cache, e.g. Redis. It helps.", ["Use a cache, e.g. Redis.", "It helps."]),
        ("Version 3.13 is out. 3.14 follows.", ["Version 3.13 is out.", "3.14 follows."]),
        ("No end mark", ["No end mark"]),
        ("3. Use it. 4. Stop it.", ["3. Use it.", "4. Stop it."]),
        ("It has 3. Then it stops.", ["It has 3.", "Then it stops."]),
        ("値は40です。次は60です。", ["値は40です。", "次は60です。"]),
        ("「はい。」と言った。", ["「はい。」", "と言った。"]),
        ("", []),
    ],
)
def test_text_is_split_after_each_sentence(text, expected):
    assert sentences(text) == expected


def test_versions_and_identifiers_stay_whole_words():
    assert words("Set `hnsw.ef_search` to 3.13²") == ["set", "hnsw.ef_search", "to", "3.13"]

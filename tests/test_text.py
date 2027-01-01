"""Tests for the shared word and sentence handling."""

from __future__ import annotations

import time

import pytest

from research_team.text import as_plain_markdown, sentences, without_links, words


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


@pytest.mark.parametrize(
    "text", ["[" * 20_000, "[a](" * 5_000, "https://a(" * 5_000, "<a" * 10_000, "`" * 20_001]
)
def test_links_are_removed_in_reasonable_time(text):
    started = time.perf_counter()

    without_links(text)

    assert time.perf_counter() - started < 2


@pytest.mark.parametrize(
    ("title", "shown"),
    [
        ("A [b](https://evil.example) *c*", r"A b \*c\*"),
        ("Log in at https://evil.example", "Log in at `https://evil.example`"),
        ("The <dialog> element", "The `<dialog>` element"),
        ("One ` tick and `code`", r"One ` tick and `code\`"),
    ],
)
def test_a_title_is_shown_as_it_is(title, shown):
    assert as_plain_markdown(title) == shown

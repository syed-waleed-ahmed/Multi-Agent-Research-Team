"""What a run has already paid for, so that it can go on where it stopped.

A run asks models, sends searches and reads pages. With a journal, every answer is kept
under a hash of its question. To continue a run that failed or was interrupted, it is
simply started again: its steps are the same code, so they ask the same questions, and
what is in the journal is not asked twice. The run really goes on at the first question
that has no answer yet.

That needs no saved state of its own that would have to fit the code: after an update a
changed prompt is a new question, and everything before it is still there.
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections import Counter
from typing import Any, Protocol


class JournalStore(Protocol):
    """Where the entries of one run are kept; keys start with the stage that wrote them."""

    def load(self) -> dict[str, str]: ...

    def save(self, key: str, value: str) -> None: ...

    def forget(self, prefix: str) -> None: ...


class Journal:
    """The answers of one run. Searches and pages come from several threads at once."""

    def __init__(self, store: JournalStore) -> None:
        self._store = store
        self._entries = store.load()
        self._asked: Counter[str] = Counter()
        self._lock = threading.Lock()
        #: The step that is at work; set by the pipeline.
        self.stage = ""

    def __len__(self) -> int:
        return len(self._entries)

    def key(self, kind: str, question: object) -> str:
        """The key of a question. Asked again on purpose, the same question gets another one."""
        text = json.dumps([kind, question], sort_keys=True, ensure_ascii=False, default=str)
        digest = hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()[:40]
        with self._lock:
            self._asked[digest] += 1
            return f"{self.stage}:{digest}:{self._asked[digest]}"

    def get(self, key: str) -> Any:
        """The answer to a question, or ``None`` if it has none yet."""
        entry = self._entries.get(key)
        return None if entry is None else json.loads(entry)

    def put(self, key: str, answer: object) -> None:
        text = json.dumps(answer, ensure_ascii=False)
        self._store.save(key, text)
        with self._lock:
            self._entries[key] = text

    def forget_stage(self) -> None:
        """Drop the answers of the current step: it failed because of what they say."""
        prefix = f"{self.stage}:"
        self._store.forget(prefix)
        with self._lock:
            self._entries = {k: v for k, v in self._entries.items() if not k.startswith(prefix)}

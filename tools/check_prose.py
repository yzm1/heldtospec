#!/usr/bin/env python3
"""Report coarse prose signals for reader-facing documentation.

This is a ranking tool, not a grammar judge. The passive-voice and abstract-
noun detectors deliberately favor recall and can produce false positives.
Vale provides line-level review comments; this script shows which pages merit
human attention first.
"""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass
from pathlib import Path

DEFAULT_PATHS = (
    Path("README.md"),
    Path("CHANGELOG.md"),
    Path("CODE_OF_CONDUCT.md"),
    Path("CONTRIBUTING.md"),
    Path("GOVERNANCE.md"),
    Path("SECURITY.md"),
    Path("SUPPORT.md"),
    Path(".github"),
    Path("docs"),
    Path("examples"),
    Path("packages"),
    Path("benchmarks"),
    Path("completions"),
    Path("src"),
    Path("tests"),
)
DEFAULT_EXCLUDES: tuple[str, ...] = ()
PLAIN_TEXT_DOCUMENTS = {"docs/llms.txt"}
WORD = re.compile(r"[A-Za-z][A-Za-z'-]*")
SENTENCE = re.compile(r"(?<=[.!?])(?:[\"')\]]+)?\s+")
PASSIVE = re.compile(
    r"\b(?:am|is|are|was|were|be|been|being)\s+"
    r"(?:[a-z]+ly\s+)?[a-z]+(?:ed|en|wn|nt)\b",
    re.IGNORECASE,
)
ABSTRACT = re.compile(r"\b[a-z]+(?:tion|sion|ment|ness|ity|ance|ence)\b", re.IGNORECASE)
FENCE = re.compile(r"^\s*(```|~~~)")
MARKDOWN_LINK = re.compile(r"!?\[([^]]*)\]\([^)]*\)")
INLINE_CODE = re.compile(r"`[^`]*`")
HTML = re.compile(r"<[^>]+>")


@dataclass(frozen=True)
class Measurement:
    path: Path
    words: int
    sentences: int
    long_sentences: int
    passive_sentences: int
    abstractions: int

    @property
    def long_rate(self) -> float:
        return self.long_sentences / self.sentences if self.sentences else 0.0

    @property
    def passive_rate(self) -> float:
        return self.passive_sentences / self.sentences if self.sentences else 0.0

    @property
    def abstraction_rate(self) -> float:
        return self.abstractions * 1000 / self.words if self.words else 0.0


def _prose(markdown: str) -> str:
    lines: list[str] = []
    in_fence = False
    for line in markdown.splitlines():
        if FENCE.match(line):
            in_fence = not in_fence
            continue
        stripped = line.strip()
        if in_fence or not stripped or stripped.startswith("|"):
            continue
        line = re.sub(r"^\s*[-*+]\s+", "", line)
        line = re.sub(r"^\s*#{1,6}\s+", "", line)
        line = MARKDOWN_LINK.sub(r"\1", line)
        line = INLINE_CODE.sub("", line)
        line = HTML.sub("", line)
        if line.strip():
            lines.append(line.strip())
    return " ".join(lines)


def measure(path: Path) -> Measurement:
    prose = _prose(path.read_text(encoding="utf-8"))
    sentences = [part.strip() for part in SENTENCE.split(prose) if part.strip()]
    word_counts = [len(WORD.findall(sentence)) for sentence in sentences]
    words = WORD.findall(prose)
    return Measurement(
        path=path,
        words=len(words),
        sentences=len(sentences),
        long_sentences=sum(count > 25 for count in word_counts),
        passive_sentences=sum(bool(PASSIVE.search(sentence)) for sentence in sentences),
        abstractions=len(ABSTRACT.findall(prose)),
    )


def discover(paths: list[Path], excludes: tuple[str, ...]) -> list[Path]:
    found: set[Path] = set()
    for path in paths:
        candidates = path.rglob("*") if path.is_dir() else (path,)
        for candidate in candidates:
            relative = candidate.as_posix().removeprefix("./")
            is_document = candidate.suffix == ".md" or relative in PLAIN_TEXT_DOCUMENTS
            if (
                candidate.is_file()
                and is_document
                and not any(relative.startswith(exclude) for exclude in excludes)
            ):
                found.add(candidate)
    return sorted(found)


def _percent(value: float) -> str:
    return f"{value:.0%}"


def render(measurements: list[Measurement]) -> str:
    rows = [
        "# Prose quality report",
        "",
        "Heuristic signals only: review flagged sentences before rewriting them.",
        "",
        "| Page | Words | Sentences >25 words | Passive candidates | Abstract nouns / 1k |",
        "|---|---:|---:|---:|---:|",
    ]
    ranked = sorted(
        measurements,
        key=lambda item: (item.passive_rate, item.abstraction_rate),
        reverse=True,
    )
    rows.extend(
        f"| `{item.path.as_posix()}` | {item.words} | "
        f"{_percent(item.long_rate)} | {_percent(item.passive_rate)} | "
        f"{item.abstraction_rate:.1f} |"
        for item in ranked
    )
    return "\n".join(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*", type=Path, default=list(DEFAULT_PATHS))
    parser.add_argument("--exclude", action="append", default=[])
    parser.add_argument("--check", action="store_true", help="Enforce thresholds")
    parser.add_argument("--max-long", type=float, default=0.20)
    parser.add_argument("--max-passive", type=float, default=0.10)
    parser.add_argument("--max-abstraction", type=float, default=45.0)
    args = parser.parse_args()

    excludes = DEFAULT_EXCLUDES + tuple(args.exclude)
    measurements = [measure(path) for path in discover(args.paths, excludes)]
    print(render(measurements))
    if not args.check:
        return 0

    failures = [
        item
        for item in measurements
        if item.long_rate > args.max_long
        or item.passive_rate > args.max_passive
        or item.abstraction_rate > args.max_abstraction
    ]
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())

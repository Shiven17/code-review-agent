"""Parse a unified diff into files and the new-side line numbers a reviewer can comment on."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

HUNK_HEADER = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


@dataclass
class DiffLine:
    new_line: int | None  # line number in the new file, None for removed lines
    kind: str  # "add", "context" or "remove"
    text: str


@dataclass
class FileDiff:
    path: str
    lines: list[DiffLine] = field(default_factory=list)
    is_deleted: bool = False

    @property
    def commentable_lines(self) -> set[int]:
        """New-side lines that appear in the diff. GitHub only accepts inline comments on these."""
        return {l.new_line for l in self.lines if l.new_line is not None}

    @property
    def added_lines(self) -> set[int]:
        return {l.new_line for l in self.lines if l.kind == "add" and l.new_line is not None}

    def numbered_text(self) -> str:
        """Render the diff with new-side line numbers so a model can cite exact lines."""
        out = [f"### {self.path}"]
        for l in self.lines:
            if l.kind == "remove":
                out.append(f"      - {l.text}")
            else:
                marker = "+" if l.kind == "add" else " "
                out.append(f"{l.new_line:>5} {marker} {l.text}")
        return "\n".join(out)


def parse_diff(diff_text: str) -> list[FileDiff]:
    files: list[FileDiff] = []
    current: FileDiff | None = None
    new_line = 0
    in_hunk = False

    for raw in diff_text.splitlines():
        if raw.startswith("diff --git "):
            current = None
            in_hunk = False
            continue
        if raw.startswith("+++ "):
            target = raw[4:].strip()
            if target == "/dev/null":
                if current is not None:
                    current.is_deleted = True
                continue
            path = target[2:] if target.startswith("b/") else target
            current = FileDiff(path=path)
            files.append(current)
            in_hunk = False
            continue
        if raw.startswith("--- "):
            # Old-side header. For deleted files the path only appears here.
            source = raw[4:].strip()
            if source != "/dev/null":
                pending = source[2:] if source.startswith("a/") else source
                current = FileDiff(path=pending)  # replaced by the +++ header unless the file was deleted
            continue
        match = HUNK_HEADER.match(raw)
        if match:
            if current is None:
                continue
            if current not in files:
                files.append(current)
            new_line = int(match.group(3))
            in_hunk = True
            continue
        if not in_hunk or current is None:
            continue
        if raw.startswith("\\"):  # "\ No newline at end of file"
            continue
        if raw.startswith("+"):
            current.lines.append(DiffLine(new_line, "add", raw[1:]))
            new_line += 1
        elif raw.startswith("-"):
            current.lines.append(DiffLine(None, "remove", raw[1:]))
        else:
            current.lines.append(DiffLine(new_line, "context", raw[1:] if raw.startswith(" ") else raw))
            new_line += 1

    return [f for f in files if not f.is_deleted]


def render_for_review(files: list[FileDiff], max_chars: int = 60_000) -> str:
    """Numbered diff for the prompt, truncated so very large pull requests stay within budget."""
    text = "\n\n".join(f.numbered_text() for f in files)
    if len(text) > max_chars:
        text = text[:max_chars] + "\n\n[diff truncated]"
    return text

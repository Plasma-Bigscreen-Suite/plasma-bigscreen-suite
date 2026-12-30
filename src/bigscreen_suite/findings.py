"""What `doctor` says about one thing: the line for a person, and the same as data.

`code` is what the bridge's status screen and tests match on; it never changes once released
(docs/contracts.md, section 16). The text may.
"""

from __future__ import annotations

from collections.abc import Iterable

# A problem is something asked for that is broken (exit status 1). A limitation is a feature this
# system cannot offer; a warning, something to know. Neither changes the exit status.
PROBLEM, WARNING, LIMITATION = "problem", "warning", "limitation"


class Finding(tuple):
    """(level, subject, message), with what the JSON adds as attributes."""

    code: str
    feature: str
    found: str
    wanted: str
    remedy: dict

    def __new__(cls, level: str, subject: str, message: str) -> Finding:
        return super().__new__(cls, (level, subject, message))

    @property
    def level(self) -> str:
        return self[0]

    def as_json(self) -> dict:
        level, component, message = self
        return {
            "level": level,
            "component": component,
            "feature": self.feature or None,
            "code": self.code,
            "message": message,
            "found": self.found or None,
            "wanted": self.wanted or None,
            "remedy": self.remedy,
        }


class Findings(list):
    def add(
        self,
        level: str,
        subject: str,
        *parts: str,
        code: str,
        feature: str = "",
        found: str = "",
        wanted: str = "",
        kind: str = "text",
        fix: Iterable[str] = (),
    ) -> None:
        """One finding. `parts` make its text; `fix` is what to do as separate lines, and `kind`
        the kind of remedy (a requirement's, or "command" for something to run as it is)."""
        finding = Finding(level, subject, "".join(parts))
        lines = list(fix)
        finding.code, finding.feature, finding.found, finding.wanted = code, feature, found, wanted
        finding.remedy = {
            "kind": kind,
            "lines": lines,
            "needs_root": any(word in line for line in lines for word in ("sudo ", "doas ", "as root: ")),
            "restart": any("restart the computer" in line for line in lines),
        }
        self.append(finding)


def block(lines: Iterable[str]) -> str:
    """Lines printed under a finding's text."""
    return "".join(f"\n    {line}" for line in lines)

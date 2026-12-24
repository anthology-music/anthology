"""Errors of the check, each with the place where it is."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Problem:
    path: str  # relative to the repository root
    line: int  # 0 if the problem concerns the whole file
    message: str

    def __str__(self) -> str:
        place = f"{self.path}:{self.line}" if self.line else self.path
        return f"{place}: {self.message}"

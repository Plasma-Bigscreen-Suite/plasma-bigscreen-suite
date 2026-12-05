"""Prints a few lines and exits with status 4."""

import sys

for i in range(50):
    print(f"line {i}", file=sys.stderr)
sys.exit(4)

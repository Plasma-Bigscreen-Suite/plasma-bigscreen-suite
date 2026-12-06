"""`python -m bigscreen_suite`, and the entry point of the released `bigscreen-suite-<version>.pyz`."""

import sys

from .cli import main

sys.exit(main())

"""Never takes a name and ignores SIGTERM."""

import signal
import sys
import time

signal.signal(signal.SIGTERM, signal.SIG_IGN)
print("ignoring SIGTERM", file=sys.stderr, flush=True)
while True:
    time.sleep(1)

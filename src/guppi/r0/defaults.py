"""R0 owner-choice defaults (spec section 10).  The owner has not chosen yet; these are the spec's recommended defaults, kept in one
place so a choice is a one-line change.  Nothing here is live configuration."""
from __future__ import annotations

from datetime import timedelta

HEARTBEAT_MINUTES = 5                      # C4: HA heartbeat interval
CURRENT_FOR = timedelta(minutes=12)        # C4: a reading is current this long after the last verified push arrives (used in R0-PR3)
INBOX_RETENTION = timedelta(hours=48)      # C5 (used in R0-PR2)
DB_DELETE_AFTER_TRIAL = timedelta(days=7)  # C5 (used in R0-PR3)
STORE_RAW_OTHER = False                    # C8: raw unlisted states stored only on owner opt-in

# Receiver limits fixed by the spec (section 3.3), parameterized for tests.
MAX_BYTES = 1024
RATE_PER_MINUTE = 30
SKEW_PAST = timedelta(minutes=10)
AHEAD_FLAG = timedelta(seconds=60)
AHEAD_MAX = timedelta(minutes=10)          # spec deviation (Bedrock PR1 re-check must-fix 5): sent_at further ahead is CLOCK_SKEW
REPLAY_WINDOW = timedelta(hours=48)

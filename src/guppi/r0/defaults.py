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
REPLAY_DIGEST_BYTES = 16              # compact HMAC-SHA256 truncated digest stored in replay.json
REPLAY_MAX_BYTES = 256 * 1024         # hard cap after pruning; sized for 48 h of heartbeats plus margin
# Offline bind allow-list (C2 / spec 230): loopback, plus VirtualBox's default host-only network.
# That the configured address is actually on a VirtualBox host-only *interface* remains a go-live check.
HOST_ONLY_CIDRS = ("127.0.0.0/8", "192.168.56.0/24")
CONNECTION_DEADLINE_S = 1.0
DRAIN_MAX_BYTES = 64 * 1024          # hidden set 3 C02: an oversize body is read to here and discarded, so the close is not a reset

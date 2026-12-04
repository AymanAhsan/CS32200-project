"""All thresholds and constants (SRS SR-2.1). Names follow the design report, 4.1."""

from os import getenv
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# Opt in locally before biometric login is available. Leave off for the demo.
DEV_MODE = getenv("BOOKSTORE_DEV_MODE") == "1"

# Purchases and promotion
FINE = 1.00
VIP_DISCOUNT = 0.10
PROMOTION_PURCHASES = 3  # promoted with MORE than this many purchases
PROMOTION_AMOUNT = 200.00  # or MORE than this much paid

# Ratings and order lists
LIST_MIN_RATINGS = 3  # a list needs MORE than this many ratings
NO_ORDER_BELOW = 2.0
TO_ORDER_ABOVE = 4.0

# Moderation
MAX_TABOO_WORDS = 3  # blocked with MORE than this many
MAX_WARNINGS = 2  # suspended or demoted with MORE than this many

# Not fixed by the spec: starting values for the team to tune.
PURCHASER_WEIGHT = 2.0
RAG_THRESHOLD = 0.60
FACE_THRESHOLD = 0.80
VOICE_THRESHOLD = 0.70
N = 10  # face images and voice clips captured at registration

# Allowed upload types
IMAGE_EXTENSIONS = frozenset({"jpg", "jpeg", "png"})
AUDIO_EXTENSIONS = frozenset({"wav", "mp3", "ogg", "webm", "m4a"})

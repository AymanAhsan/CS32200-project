"""All thresholds and constants (SRS SR-2.1). Names follow the design report, 4.1."""

from os import getenv
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
MODELS_DIR = ROOT_DIR / "models"  # trained face/voice weights (gitignored)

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
N = 3  # face images or voice clips needed at registration

# Face and voice login (UC-01, UC-13)
# Class for strangers: data/faces/_unknown/ and data/voices/_unknown/
UNKNOWN_LABEL = "_unknown"
FACE_MARGIN = 0.20  # widen the detected face box by this share on each side
FACE_IMAGE_SIZE = 128  # classifier input size in pixels
FACE_EPOCHS = 20
FACE_VAL_SHARE = 0.2  # share of each person's crops kept for validation
VOICE_SAMPLE_RATE = 16000
VOICE_MFCC = 20  # MFCC coefficients per frame
MIN_VOICE_SECONDS = 1.0  # shorter clips (after trimming silence) are rejected
MIN_VOICE_RMS = 0.005  # quieter clips count as silence

# Chat (UC-05): local Ollama models
LLM_MODEL = "llama3.2:3b"
EMBED_MODEL = "nomic-embed-text"
LLM_TIMEOUT = 60.0  # seconds before "The assistant is unavailable right now"
RAG_TOP_K = 3  # store-document chunks given to the LLM
RAG_CHUNK_WORDS = 120  # paragraphs are packed into chunks of about this size

# Allowed upload types
IMAGE_EXTENSIONS = frozenset({"jpg", "jpeg", "png"})
AUDIO_EXTENSIONS = frozenset({"wav", "mp3", "ogg", "webm", "m4a"})

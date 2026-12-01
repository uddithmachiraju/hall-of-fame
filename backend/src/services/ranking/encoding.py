"""Score encoding shared by every ranking backend (kept free of settings/IO imports)."""

BUCKET_BITS = 22
SCORE_SHIFT = 1 << BUCKET_BITS
MAX_BUCKET = SCORE_SHIFT - 1
MAX_SCORE = (1 << 31) - 1

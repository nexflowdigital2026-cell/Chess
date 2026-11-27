"""Ρυθμίσεις από μεταβλητές περιβάλλοντος (.env του server)."""
import os


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def _bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


DATA_DIR = os.environ.get("DATA_DIR", os.path.join(os.path.dirname(__file__), "..", "..", "data"))
DB_PATH = os.environ.get("DB_PATH", os.path.join(DATA_DIR, "chess.sqlite3"))

# Stockfish
STOCKFISH_PATH = os.environ.get("STOCKFISH_PATH", "stockfish")
# Worker (αναλύσεις παρτίδων): 4 threads, 512 MB hash, μία ανάλυση τη φορά
WORKER_THREADS = _int("STOCKFISH_THREADS", 4)
WORKER_HASH_MB = _int("STOCKFISH_HASH_MB", 512)
ANALYSIS_NODES = _int("ANALYSIS_NODES", 1_500_000)
# API (κινήσεις bots, γρήγορες αναλύσεις του coach): μικρή μηχανή
API_THREADS = _int("API_STOCKFISH_THREADS", 1)
API_HASH_MB = _int("API_STOCKFISH_HASH_MB", 64)
QUICK_NODES = _int("QUICK_NODES", 400_000)

# Λογαριασμοί
COOKIE_SECURE = _bool("COOKIE_SECURE", False)
SESSION_DAYS = _int("SESSION_DAYS", 60)

# LLM μέσω OpenRouter (https://openrouter.ai). Ένα key για όλα τα μοντέλα.
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")
OPENROUTER_BASE_URL = os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
# Claude Haiku 5.5: 55% στα chess puzzles του Epoch AI με $0,10/$0,50 ανά 1M tokens,
# η καλύτερη επίδοση στο σκάκι στην πιο φθηνή κατηγορία τιμών. Έχει tool calling και vision.
LLM_EXPLAIN_MODEL = os.environ.get("LLM_EXPLAIN_MODEL", "anthropic/claude-haiku-5.5")
LLM_COACH_MODEL = os.environ.get("LLM_COACH_MODEL", "anthropic/claude-haiku-5.5")
LLM_VISION_MODEL = os.environ.get("LLM_VISION_MODEL", "anthropic/claude-haiku-5.5")
# Προαιρετικό εφεδρικό μοντέλο αν το κύριο δεν είναι διαθέσιμο (π.χ. deepseek/deepseek-v4.1-flash)
LLM_FALLBACK_MODEL = os.environ.get("LLM_FALLBACK_MODEL", "")
DEFAULT_MONTHLY_LIMIT_USD = _float("DEFAULT_MONTHLY_LIMIT_USD", 2.0)

# Συγχρονισμός
SYNC_INTERVAL_MIN = _int("SYNC_INTERVAL_MIN", 60)
SYNC_MAX_GAMES = _int("SYNC_MAX_GAMES", 300)  # όριο ανά sync για την πρώτη φορά
AUTO_ANALYZE = _bool("AUTO_ANALYZE", True)
# Το Chess.com ζητά User-Agent με στοιχεία επικοινωνίας. Βάλε το δικό σου αν θες.
HTTP_USER_AGENT = os.environ.get("HTTP_USER_AGENT", "selfhosted-chess-coach/1.0")
LICHESS_TOKEN = os.environ.get("LICHESS_TOKEN", "")

# Puzzles: υποσύνολο της βάσης του Lichess που φορτώνεται στην πρώτη εκκίνηση
AUTO_IMPORT_PUZZLES = _bool("AUTO_IMPORT_PUZZLES", True)
PUZZLE_LIMIT = _int("PUZZLE_LIMIT", 500_000)

# Opening trainer
OPENING_MAX_PLY = _int("OPENING_MAX_PLY", 20)
OPENING_COVERAGE = _float("OPENING_COVERAGE", 0.85)
OPENING_MAX_NODES = _int("OPENING_MAX_NODES", 300)
OPENING_MIN_GAMES = _int("OPENING_MIN_GAMES", 200)
OPENING_MAX_CP_LOSS = _int("OPENING_MAX_CP_LOSS", 30)

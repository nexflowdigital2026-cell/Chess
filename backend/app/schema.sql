-- Σχήμα της βάσης SQLite. Εκτελείται σε κάθε εκκίνηση (IF NOT EXISTS).

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name TEXT NOT NULL DEFAULT '',
    password_hash TEXT NOT NULL,
    is_admin INTEGER NOT NULL DEFAULT 0,
    lang TEXT NOT NULL DEFAULT 'el',
    chesscom_username TEXT,
    lichess_username TEXT,
    monthly_limit_usd REAL,           -- NULL = χωρίς όριο
    blunder_shield INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS invites (
    code TEXT PRIMARY KEY,
    created_by INTEGER REFERENCES users(id),
    note TEXT,
    used_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    used_at TEXT
);

CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    payload TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'queued',   -- queued / running / done / error
    progress REAL NOT NULL DEFAULT 0,
    message TEXT,
    priority INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    started_at TEXT,
    finished_at TEXT
);
CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status, priority DESC, id);

CREATE TABLE IF NOT EXISTS sync_state (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    source TEXT NOT NULL,
    archive TEXT NOT NULL,     -- URL μηνιαίου αρχείου (chess.com) ή 'since' (lichess)
    value TEXT,
    synced_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, source, archive)
);

CREATE TABLE IF NOT EXISTS games (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    source TEXT NOT NULL,              -- chesscom / lichess / pgn
    source_id TEXT NOT NULL,
    url TEXT,
    pgn TEXT NOT NULL,
    white TEXT, black TEXT,
    white_elo INTEGER, black_elo INTEGER,
    user_color TEXT,                   -- white / black
    result TEXT,                       -- 1-0 / 0-1 / 1/2-1/2 / *
    user_result TEXT,                  -- win / loss / draw
    termination TEXT,
    time_control TEXT,
    time_class TEXT,                   -- bullet / blitz / rapid / classical / daily
    initial_seconds INTEGER,
    increment INTEGER,
    eco TEXT,
    opening TEXT,
    played_at TEXT,
    ply_count INTEGER,
    accuracy_white REAL,
    accuracy_black REAL,
    analysis_status TEXT NOT NULL DEFAULT 'none',  -- none / queued / running / done / error
    analyzed_at TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (user_id, source, source_id)
);
CREATE INDEX IF NOT EXISTS games_user_date ON games(user_id, played_at DESC);

CREATE TABLE IF NOT EXISTS moves (
    game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    ply INTEGER NOT NULL,              -- 1 = πρώτη κίνηση των λευκών
    color TEXT NOT NULL,               -- white / black
    san TEXT NOT NULL,
    uci TEXT NOT NULL,
    fen_before TEXT NOT NULL,
    fen_after TEXT NOT NULL,
    clock REAL,                        -- δευτερόλεπτα που έμειναν μετά την κίνηση
    time_spent REAL,
    cp_before INTEGER, mate_before INTEGER,   -- POV λευκών
    cp_after INTEGER, mate_after INTEGER,
    win_before REAL,                   -- Win% του παίκτη που κινείται, πριν
    win_after REAL,                    -- Win% του ίδιου παίκτη, μετά
    win_loss REAL,
    accuracy REAL,
    grade TEXT,
    is_best INTEGER,
    best_uci TEXT, best_san TEXT,
    best_line TEXT,                    -- SAN, γραμμή του Stockfish από τη θέση πριν
    reply_line TEXT,                   -- SAN, η γραμμή του Stockfish μετά την κίνηση
    miss INTEGER NOT NULL DEFAULT 0,
    turning_point INTEGER NOT NULL DEFAULT 0,
    phase TEXT,                        -- opening / middlegame / endgame
    tactic TEXT,                       -- θέμα τακτικής (για λάθη)
    PRIMARY KEY (game_id, ply)
);

CREATE TABLE IF NOT EXISTS evals (
    fen TEXT PRIMARY KEY,              -- EPD (χωρίς μετρητές κινήσεων)
    nodes INTEGER NOT NULL,
    depth INTEGER,
    cp INTEGER, mate INTEGER,          -- POV λευκών
    pv1 TEXT,
    cp2 INTEGER, mate2 INTEGER,
    pv2 TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS explanations (
    fen TEXT NOT NULL,
    move_uci TEXT NOT NULL,
    lang TEXT NOT NULL,
    text TEXT NOT NULL,
    model TEXT,
    edited INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (fen, move_uci, lang)
);

-- Ονόματα ανοιγμάτων (lichess-org/chess-openings, CC0). Κοινά.
CREATE TABLE IF NOT EXISTS opening_names (
    id INTEGER PRIMARY KEY,
    eco TEXT NOT NULL,
    name TEXT NOT NULL,
    pgn TEXT NOT NULL,
    uci TEXT NOT NULL,
    epd TEXT NOT NULL,
    ply INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS opening_names_epd ON opening_names(epd);

-- Ρεπερτόρια (κοινά). Οι χρήστες τα προσθέτουν στη λίστα τους (user_openings).
CREATE TABLE IF NOT EXISTS openings (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    eco TEXT,
    color TEXT NOT NULL,               -- white / black: το χρώμα του μαθητή
    source TEXT NOT NULL,              -- explorer / engine / pgn / study
    root_epd TEXT,                     -- η θέση όπου «μπαίνει» μια παρτίδα στο ρεπερτόριο
    start_uci TEXT NOT NULL DEFAULT '',
    message TEXT,
    status TEXT NOT NULL DEFAULT 'ready',
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS opening_nodes (
    id INTEGER PRIMARY KEY,
    opening_id INTEGER NOT NULL REFERENCES openings(id) ON DELETE CASCADE,
    parent_id INTEGER REFERENCES opening_nodes(id) ON DELETE CASCADE,
    ply INTEGER NOT NULL,
    fen_before TEXT NOT NULL,
    fen_after TEXT NOT NULL,
    move_uci TEXT NOT NULL,
    move_san TEXT NOT NULL,
    is_user_move INTEGER NOT NULL,
    frequency REAL,                    -- ποσοστό παρτίδων (για τις κινήσεις του αντιπάλου)
    games INTEGER,
    comment TEXT,
    explanation TEXT,
    UNIQUE (opening_id, fen_before, move_uci)
);
CREATE INDEX IF NOT EXISTS opening_nodes_parent ON opening_nodes(opening_id, parent_id);

CREATE TABLE IF NOT EXISTS user_openings (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    opening_id INTEGER NOT NULL REFERENCES openings(id) ON DELETE CASCADE,
    added_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, opening_id)
);

CREATE TABLE IF NOT EXISTS repertoire_deviations (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    opening_id INTEGER NOT NULL REFERENCES openings(id) ON DELETE CASCADE,
    game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    ply INTEGER NOT NULL,
    who TEXT NOT NULL,                 -- user / opponent
    played_san TEXT NOT NULL,
    expected_san TEXT,
    node_id INTEGER,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (game_id, opening_id)
);

CREATE TABLE IF NOT EXISTS explorer_cache (
    fen TEXT PRIMARY KEY,
    data TEXT NOT NULL,
    fetched_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Puzzles: κοινά από το Lichess (user_id NULL) ή από τις παρτίδες ενός χρήστη.
-- fen = θέση όπου παίζει ο λύτης. solution = κινήσεις UCI (λύτης, αντίπαλος, ...).
CREATE TABLE IF NOT EXISTS puzzles (
    id TEXT PRIMARY KEY,
    fen TEXT NOT NULL,
    setup_uci TEXT,                    -- η κίνηση του αντιπάλου πριν από το puzzle (Lichess)
    solution TEXT NOT NULL,
    rating INTEGER NOT NULL DEFAULT 1500,
    rating_dev INTEGER,
    popularity INTEGER,
    plays INTEGER,
    themes TEXT NOT NULL DEFAULT '',
    opening_tags TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'lichess',  -- lichess / blunder / miss
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    game_id INTEGER REFERENCES games(id) ON DELETE CASCADE,
    ply INTEGER,
    threat_uci TEXT,                   -- τι απειλεί ο αντίπαλος (Blunder Shield)
    played_uci TEXT                    -- τι έπαιξες στην παρτίδα
);
CREATE INDEX IF NOT EXISTS puzzles_rating ON puzzles(source, rating);
CREATE INDEX IF NOT EXISTS puzzles_user ON puzzles(user_id, source);

CREATE TABLE IF NOT EXISTS review_cards (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,                -- opening / blunder / puzzle
    ref TEXT NOT NULL,                 -- opening_nodes.id ή puzzles.id
    fen TEXT NOT NULL,
    answer_uci TEXT NOT NULL,
    fsrs TEXT NOT NULL,
    due TEXT NOT NULL,
    reps INTEGER NOT NULL DEFAULT 0,
    lapses INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (user_id, kind, ref)
);
CREATE INDEX IF NOT EXISTS review_cards_due ON review_cards(user_id, kind, due);

CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,                -- puzzle / daily / opening / blunder / woodpecker / conversion / brain:<game> / sparring
    ref TEXT,
    correct INTEGER,
    score REAL,
    time_ms INTEGER,
    extra TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS attempts_user ON attempts(user_id, kind, created_at);

CREATE TABLE IF NOT EXISTS ratings (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,                -- puzzle / brain:<game>
    rating REAL NOT NULL,
    rd REAL NOT NULL,
    vol REAL NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, kind)
);

CREATE TABLE IF NOT EXISTS rating_history (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    rating REAL NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS woodpecker_sets (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    puzzle_ids TEXT NOT NULL,          -- JSON
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS woodpecker_cycles (
    id INTEGER PRIMARY KEY,
    set_id INTEGER NOT NULL REFERENCES woodpecker_sets(id) ON DELETE CASCADE,
    started_at TEXT NOT NULL DEFAULT (datetime('now')),
    finished_at TEXT,
    position INTEGER NOT NULL DEFAULT 0,
    solved INTEGER NOT NULL DEFAULT 0,
    correct INTEGER NOT NULL DEFAULT 0,
    time_ms INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS sparring_games (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,                -- bot / conversion / opening / from_game
    bot_elo INTEGER,
    start_fen TEXT NOT NULL,
    user_color TEXT NOT NULL,
    pgn TEXT,
    result TEXT,                       -- win / loss / draw / resigned
    ref TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS coach_conversations (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS coach_messages (
    id INTEGER PRIMARY KEY,
    conversation_id INTEGER NOT NULL REFERENCES coach_conversations(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role TEXT NOT NULL,                -- user / assistant
    text TEXT NOT NULL,
    game_id INTEGER REFERENCES games(id) ON DELETE SET NULL,
    fen TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS llm_usage (
    id INTEGER PRIMARY KEY,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    model TEXT NOT NULL,
    purpose TEXT NOT NULL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cache_read_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS llm_usage_user ON llm_usage(user_id, created_at);

CREATE TABLE IF NOT EXISTS daily_plans (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    day TEXT NOT NULL,
    tasks TEXT NOT NULL,
    PRIMARY KEY (user_id, day)
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

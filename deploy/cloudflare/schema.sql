-- Cloudflare D1 schema for unified inbox, search misses, and delegation reviews
-- Shared seamlessly between Railway (primary) and Render (standby) origins.

CREATE TABLE IF NOT EXISTS inbox_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    at TEXT NOT NULL,
    data TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'new'
);
CREATE INDEX IF NOT EXISTS idx_inbox_status ON inbox_items(status, id DESC);

CREATE TABLE IF NOT EXISTS search_misses (
    q TEXT PRIMARY KEY,
    n INTEGER NOT NULL DEFAULT 1,
    last TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_misses_n ON search_misses(n DESC, last DESC);

CREATE TABLE IF NOT EXISTS delegation_reviews (
    delegation_id TEXT PRIMARY KEY,
    law TEXT NOT NULL,
    num TEXT NOT NULL,
    decision TEXT NOT NULL,          -- verified | rejected | retarget
    target_law TEXT,
    target_article TEXT,
    reviewer TEXT NOT NULL DEFAULT 'admin',
    note TEXT,
    updated_at TEXT NOT NULL,
    synced INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_reviews_law ON delegation_reviews(law, synced);
CREATE INDEX IF NOT EXISTS idx_reviews_synced ON delegation_reviews(synced, updated_at DESC);

-- Recorded links between organisations and people, a watch list, and collected addresses.
CREATE TABLE IF NOT EXISTS org_link (
    id INTEGER PRIMARY KEY, from_org TEXT NOT NULL, from_key TEXT NOT NULL CHECK (from_key <> ''),
    to_org TEXT NOT NULL, to_key TEXT NOT NULL CHECK (to_key <> ''),
    kind TEXT NOT NULL CHECK (kind IN ('owner','board','founder','trustee','shareholder','partner')),
    ended_on TEXT, source_url TEXT NOT NULL CHECK (source_url <> ''), is_synthetic INTEGER NOT NULL DEFAULT 0,
    UNIQUE (from_key, to_key, kind)
);
CREATE TABLE IF NOT EXISTS person_link (
    id INTEGER PRIMARY KEY, contact_id INTEGER NOT NULL REFERENCES contact(id) ON DELETE CASCADE,
    org_name TEXT NOT NULL, org_key TEXT NOT NULL CHECK (org_key <> ''),
    kind TEXT NOT NULL CHECK (kind IN ('employment','board','founder','trustee')),
    ended_on TEXT, source_url TEXT NOT NULL CHECK (source_url <> ''), is_synthetic INTEGER NOT NULL DEFAULT 0,
    UNIQUE (contact_id, org_key, kind)
);
CREATE TABLE IF NOT EXISTS watch_entity (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, name_key TEXT NOT NULL UNIQUE CHECK (name_key <> ''),
    reason TEXT NOT NULL CHECK (reason IN ('sanctions','human_rights','labour','weapons','other')),
    source_url TEXT NOT NULL CHECK (source_url <> ''), is_synthetic INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS seen_link (
    url TEXT PRIMARY KEY, score INTEGER, outcome TEXT NOT NULL CHECK (outcome IN ('review','below','known','refused')),
    at TEXT NOT NULL
);

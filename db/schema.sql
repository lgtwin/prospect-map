-- prospect-map schema (SQLite)
-- Two groups of tables:
--   1. Discovery: real public records, every row traceable to a source.
--   2. Stewardship (CRM): synthetic demo data only.
-- Derived figures (lifetime total, campaign total, last gift date) are never
-- stored; they live in db/views.sql so the numbers cannot drift apart.

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------- discovery

CREATE TABLE IF NOT EXISTS source (
    id            INTEGER PRIMARY KEY,
    kind          TEXT NOT NULL CHECK (kind IN
                    ('funder_graph', 'propublica', 'irs_efile', 'gdelt', 'manual')),
    url           TEXT NOT NULL,
    retrieved_at  TEXT NOT NULL,              -- ISO 8601, UTC
    version       TEXT,                       -- dataset version when the source has one
    UNIQUE (kind, url)
);

CREATE TABLE IF NOT EXISTS topic (
    id        INTEGER PRIMARY KEY,
    slug      TEXT NOT NULL UNIQUE,
    name      TEXT NOT NULL,
    keywords  TEXT NOT NULL                   -- JSON array of search terms
);

CREATE TABLE IF NOT EXISTS org (
    id          INTEGER PRIMARY KEY,
    ein         TEXT UNIQUE,                  -- nine digits, no dash; NULL when unknown
    name        TEXT NOT NULL,
    name_key    TEXT NOT NULL,                -- normalised name used for matching
    kind        TEXT NOT NULL CHECK (kind IN
                  ('foundation', 'company', 'charity', 'other')),
    state       TEXT,
    country     TEXT NOT NULL DEFAULT 'US',
    ntee_code   TEXT,
    assets_usd  INTEGER,
    is_peer     INTEGER NOT NULL DEFAULT 0 CHECK (is_peer IN (0, 1)),
    is_existing_supporter INTEGER NOT NULL DEFAULT 0
                  CHECK (is_existing_supporter IN (0, 1)),
    source_id   INTEGER REFERENCES source(id)
);
CREATE INDEX IF NOT EXISTS idx_org_name_key ON org(name_key);

CREATE TABLE IF NOT EXISTS topic_peer (      -- which peer organisations define a topic
    topic_id  INTEGER NOT NULL REFERENCES topic(id),
    org_id    INTEGER NOT NULL REFERENCES org(id),
    PRIMARY KEY (topic_id, org_id)
);

CREATE TABLE IF NOT EXISTS person (          -- public office-holders only
    id           INTEGER PRIMARY KEY,
    name         TEXT NOT NULL,
    public_role  TEXT NOT NULL,
    source_id    INTEGER NOT NULL REFERENCES source(id)
);

CREATE TABLE IF NOT EXISTS grant_record (
    id               INTEGER PRIMARY KEY,
    funder_org_id    INTEGER NOT NULL REFERENCES org(id),
    recipient_org_id INTEGER NOT NULL REFERENCES org(id),
    tax_year         INTEGER NOT NULL,
    amount_usd       INTEGER NOT NULL CHECK (amount_usd >= 0),
    purpose          TEXT,
    match_confidence REAL CHECK (match_confidence BETWEEN 0 AND 1),
    confirmed        INTEGER NOT NULL DEFAULT 0 CHECK (confirmed IN (0, 1)),
    filing_object_id TEXT,
    source_id        INTEGER NOT NULL REFERENCES source(id),
    UNIQUE (funder_org_id, recipient_org_id, tax_year, amount_usd, filing_object_id)
);
CREATE INDEX IF NOT EXISTS idx_grant_funder ON grant_record(funder_org_id);
CREATE INDEX IF NOT EXISTS idx_grant_recipient ON grant_record(recipient_org_id);

CREATE TABLE IF NOT EXISTS affiliation (     -- board and officer roles
    id         INTEGER PRIMARY KEY,
    person_id  INTEGER NOT NULL REFERENCES person(id),
    org_id     INTEGER NOT NULL REFERENCES org(id),
    role       TEXT NOT NULL,
    year       INTEGER,
    source_id  INTEGER NOT NULL REFERENCES source(id)
);

CREATE TABLE IF NOT EXISTS mention (         -- public participation signals from news
    id         INTEGER PRIMARY KEY,
    org_id     INTEGER REFERENCES org(id),
    person_id  INTEGER REFERENCES person(id),
    topic_id   INTEGER NOT NULL REFERENCES topic(id),
    event      TEXT NOT NULL,
    role       TEXT NOT NULL CHECK (role IN ('sponsor', 'host', 'speaker')),
    occurred_on TEXT,
    source_id  INTEGER NOT NULL REFERENCES source(id),
    CHECK (org_id IS NOT NULL OR person_id IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS score (
    org_id       INTEGER NOT NULL REFERENCES org(id),
    topic_id     INTEGER NOT NULL REFERENCES topic(id),
    giving       REAL NOT NULL CHECK (giving BETWEEN 0 AND 100),
    relevance    REAL NOT NULL CHECK (relevance BETWEEN 0 AND 100),
    overlap      REAL NOT NULL CHECK (overlap BETWEEN 0 AND 100),
    total        REAL NOT NULL CHECK (total BETWEEN 0 AND 100),
    explanation  TEXT NOT NULL,
    computed_at  TEXT NOT NULL,
    PRIMARY KEY (org_id, topic_id)
);

CREATE TABLE IF NOT EXISTS review (          -- human decision on each prospect
    org_id      INTEGER PRIMARY KEY REFERENCES org(id),
    status      TEXT NOT NULL DEFAULT 'auto' CHECK (status IN
                  ('auto', 'confirmed', 'on_hold', 'excluded')),
    note        TEXT,
    reviewed_on TEXT
);

CREATE TABLE IF NOT EXISTS diligence (
    id         INTEGER PRIMARY KEY,
    org_id     INTEGER NOT NULL REFERENCES org(id),
    item       TEXT NOT NULL,
    result     TEXT NOT NULL CHECK (result IN ('flag', 'not_found', 'not_checked')),
    source_id  INTEGER REFERENCES source(id)
);

CREATE TABLE IF NOT EXISTS draft (           -- AI output waits here for human approval
    id          INTEGER PRIMARY KEY,
    org_id      INTEGER NOT NULL REFERENCES org(id),
    kind        TEXT NOT NULL CHECK (kind IN ('profile', 'diligence', 'email')),
    body        TEXT NOT NULL,               -- JSON: sentences with source ids
    model       TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    approved    INTEGER NOT NULL DEFAULT 0 CHECK (approved IN (0, 1))
);

-- ------------------------------------------------- stewardship (synthetic)

CREATE TABLE IF NOT EXISTS donor (
    id              INTEGER PRIMARY KEY,
    name            TEXT NOT NULL,
    nationality     TEXT,
    language        TEXT,
    preferred_title TEXT,
    interest_topic  TEXT,
    stage           TEXT NOT NULL CHECK (stage IN
                      ('identified', 'qualified', 'cultivating', 'asked', 'stewarding')),
    owner           TEXT,
    notes           TEXT
);

CREATE TABLE IF NOT EXISTS campaign (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    starts_on   TEXT NOT NULL,
    ends_on     TEXT NOT NULL,
    goal_usd    INTEGER NOT NULL CHECK (goal_usd > 0)
);

CREATE TABLE IF NOT EXISTS pledge (          -- reserved for pledge-vs-receipt matching
    id          INTEGER PRIMARY KEY,
    donor_id    INTEGER NOT NULL REFERENCES donor(id),
    campaign_id INTEGER REFERENCES campaign(id),
    pledged_on  TEXT NOT NULL,
    amount_usd  INTEGER NOT NULL CHECK (amount_usd > 0)
);

CREATE TABLE IF NOT EXISTS gift (
    id          INTEGER PRIMARY KEY,
    donor_id    INTEGER NOT NULL REFERENCES donor(id),
    campaign_id INTEGER REFERENCES campaign(id),
    pledge_id   INTEGER REFERENCES pledge(id),
    received_on TEXT NOT NULL,
    amount_usd  INTEGER NOT NULL CHECK (amount_usd > 0),
    currency    TEXT NOT NULL DEFAULT 'USD'
);
CREATE INDEX IF NOT EXISTS idx_gift_donor ON gift(donor_id);

CREATE TABLE IF NOT EXISTS interaction (
    id          INTEGER PRIMARY KEY,
    donor_id    INTEGER NOT NULL REFERENCES donor(id),
    kind        TEXT NOT NULL CHECK (kind IN ('email', 'call', 'meeting', 'event')),
    summary     TEXT NOT NULL,
    occurred_on TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS task (
    id        INTEGER PRIMARY KEY,
    donor_id  INTEGER NOT NULL REFERENCES donor(id),
    title     TEXT NOT NULL,
    due_on    TEXT NOT NULL,
    done      INTEGER NOT NULL DEFAULT 0 CHECK (done IN (0, 1))
);

-- Event participation: raw items -> human triage -> extraction -> contacts.
CREATE TABLE IF NOT EXISTS raw_item (
    id INTEGER PRIMARY KEY,
    input_kind TEXT NOT NULL CHECK (input_kind IN ('url','text','file')),
    url TEXT UNIQUE, title TEXT NOT NULL, publisher TEXT, published_on TEXT, language TEXT,
    body TEXT NOT NULL, body_sha256 TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new','later','accepted','rejected','extracted','failed')),
    reject_reason TEXT CHECK (reject_reason IN
        ('not_relevant','no_named_people','duplicate','unreliable_source','political','other')),
    decided_at TEXT, is_synthetic INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL,
    CHECK (status <> 'rejected' OR reject_reason IS NOT NULL)
);
CREATE TABLE IF NOT EXISTS triage_log (
    id INTEGER PRIMARY KEY, raw_item_id INTEGER NOT NULL REFERENCES raw_item(id),
    old_status TEXT NOT NULL, old_reason TEXT, new_status TEXT NOT NULL, at TEXT NOT NULL,
    undone INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS contact (
    id INTEGER PRIMARY KEY, external_id TEXT UNIQUE, full_name TEXT NOT NULL, native_name TEXT,
    name_key TEXT NOT NULL CHECK (name_key <> ''), org_name TEXT, org_key TEXT, public_title TEXT,
    record_kind TEXT NOT NULL CHECK (record_kind IN ('existing','prospect')),
    reported_lifetime_usd REAL,                 -- total the source reports, kept apart from listed gifts
    data_issues TEXT NOT NULL DEFAULT '[]',     -- JSON list of problems found in the source record
    is_synthetic INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_contact_key ON contact(name_key);
CREATE TABLE IF NOT EXISTS contact_alias (
    contact_id INTEGER NOT NULL REFERENCES contact(id) ON DELETE CASCADE,
    alias TEXT NOT NULL, alias_key TEXT NOT NULL CHECK (alias_key <> ''), PRIMARY KEY (contact_id, alias_key)
);
CREATE TABLE IF NOT EXISTS contact_gift (
    id INTEGER PRIMARY KEY, contact_id INTEGER NOT NULL REFERENCES contact(id) ON DELETE CASCADE,
    received_on TEXT NOT NULL, amount_usd REAL NOT NULL CHECK (amount_usd >= 0), source_note TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_contact_gift ON contact_gift(contact_id);
CREATE TABLE IF NOT EXISTS event (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, name_key TEXT NOT NULL, starts_on TEXT,
    city TEXT, country TEXT, host_org TEXT, event_kind TEXT NOT NULL,
    raw_item_id INTEGER NOT NULL REFERENCES raw_item(id)
);
CREATE TABLE IF NOT EXISTS event_topic (
    event_id INTEGER NOT NULL REFERENCES event(id) ON DELETE CASCADE, topic_slug TEXT NOT NULL,
    evidence_quote TEXT NOT NULL, PRIMARY KEY (event_id, topic_slug)
);
CREATE TABLE IF NOT EXISTS participation (
    id INTEGER PRIMARY KEY, contact_id INTEGER NOT NULL REFERENCES contact(id) ON DELETE CASCADE,
    event_id INTEGER NOT NULL REFERENCES event(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('host','sponsor','donor','keynote','speaker','panelist','attendee')),
    evidence_quote TEXT NOT NULL, raw_item_id INTEGER NOT NULL REFERENCES raw_item(id),
    match_id INTEGER, UNIQUE (contact_id, event_id, role)
);
-- What an organisation funds or runs. Kept on the organisation: it is not a
-- person's gift. People are connected at ranking time through the post they hold.
CREATE TABLE IF NOT EXISTS org_programme (
    id INTEGER PRIMARY KEY, org_name TEXT NOT NULL, org_key TEXT NOT NULL CHECK (org_key <> ''),
    programme TEXT NOT NULL, support TEXT NOT NULL CHECK (support IN ('funds','runs','partners')),
    country TEXT, reported_on TEXT, topics TEXT NOT NULL DEFAULT '[]', evidence_quote TEXT NOT NULL,
    raw_item_id INTEGER NOT NULL REFERENCES raw_item(id), UNIQUE (org_key, programme, raw_item_id)
);
CREATE INDEX IF NOT EXISTS idx_org_programme ON org_programme(org_key);
CREATE TABLE IF NOT EXISTS extraction (
    id INTEGER PRIMARY KEY, raw_item_id INTEGER NOT NULL REFERENCES raw_item(id),
    model TEXT NOT NULL, prompt_version TEXT NOT NULL, output_json TEXT, dropped_json TEXT,
    valid INTEGER NOT NULL, error TEXT, seconds REAL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS match_case (
    id INTEGER PRIMARY KEY, extraction_id INTEGER NOT NULL REFERENCES extraction(id),
    event_id INTEGER NOT NULL REFERENCES event(id), person_json TEXT NOT NULL, candidates_json TEXT NOT NULL,
    decision TEXT NOT NULL DEFAULT 'pending' CHECK (decision IN ('pending','auto','same','new')),
    contact_id INTEGER REFERENCES contact(id) ON DELETE SET NULL,
    created_contact INTEGER NOT NULL DEFAULT 0, org_differs INTEGER NOT NULL DEFAULT 0, decided_at TEXT
);
CREATE TABLE IF NOT EXISTS not_same (
    name_key TEXT NOT NULL, org_key TEXT NOT NULL, contact_id INTEGER NOT NULL REFERENCES contact(id) ON DELETE CASCADE,
    PRIMARY KEY (name_key, org_key, contact_id)
);

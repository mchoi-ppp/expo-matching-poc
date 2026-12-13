CREATE TABLE IF NOT EXISTS catalog_groups (
    id TEXT PRIMARY KEY,
    payload TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS catalog_documents (
    image_id TEXT NOT NULL,
    page_id TEXT NOT NULL,
    PRIMARY KEY (image_id, page_id)
);

CREATE TABLE IF NOT EXISTS catalog_facts (
    group_id TEXT REFERENCES catalog_groups ON DELETE CASCADE,
    fact_id TEXT NOT NULL,
    payload TEXT NOT NULL,
    PRIMARY KEY (group_id, fact_id)
);

CREATE TABLE IF NOT EXISTS catalog_quotes (
    group_id TEXT NOT NULL,
    fact_id TEXT NOT NULL,
    position INTEGER NOT NULL,
    image_id TEXT,
    page_id TEXT,
    payload TEXT NOT NULL,
    PRIMARY KEY (group_id, fact_id, position),
    FOREIGN KEY (group_id, fact_id) REFERENCES catalog_facts ON DELETE CASCADE,
    FOREIGN KEY (image_id, page_id) REFERENCES catalog_documents
);

CREATE TABLE IF NOT EXISTS originals (
    id TEXT PRIMARY KEY,
    payload TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS review_items (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    group_id TEXT REFERENCES catalog_groups,
    original_id TEXT REFERENCES originals,
    fingerprint TEXT NOT NULL,
    revision TEXT NOT NULL,
    payload TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS edges (
    id TEXT PRIMARY KEY REFERENCES review_items ON DELETE CASCADE,
    subject TEXT REFERENCES review_items ON DELETE CASCADE,
    predicate TEXT,
    object TEXT REFERENCES review_items ON DELETE CASCADE,
    role TEXT REFERENCES review_items ON DELETE SET NULL,
    product TEXT REFERENCES review_items ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS proposal_edges (
    proposal_id TEXT PRIMARY KEY REFERENCES review_items ON DELETE CASCADE,
    edge_id TEXT NOT NULL REFERENCES edges ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS item_facts (
    item_id TEXT REFERENCES review_items ON DELETE CASCADE,
    group_id TEXT NOT NULL,
    fact_id TEXT NOT NULL,
    PRIMARY KEY (item_id, group_id, fact_id),
    FOREIGN KEY (group_id, fact_id) REFERENCES catalog_facts ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS item_claims (
    item_id TEXT REFERENCES review_items ON DELETE CASCADE,
    claim_id TEXT REFERENCES review_items ON DELETE CASCADE,
    PRIMARY KEY (item_id, claim_id)
);

CREATE TABLE IF NOT EXISTS review_history (
    sequence INTEGER PRIMARY KEY,
    item_id TEXT NOT NULL,
    revision TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('승인', '보류', '반려')),
    note TEXT NOT NULL,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS graph_metadata (
    name TEXT PRIMARY KEY,
    payload TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS results (
    group_id TEXT PRIMARY KEY REFERENCES catalog_groups ON DELETE CASCADE,
    payload TEXT NOT NULL
);

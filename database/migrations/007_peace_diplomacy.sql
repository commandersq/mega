-- Non-combat diplomacy: peace proposals and treaties.
CREATE TABLE IF NOT EXISTS ww_peace_offers (
    id BIGSERIAL PRIMARY KEY,
    from_country TEXT NOT NULL,
    to_country TEXT NOT NULL,
    terms TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL,
    resolved_at TEXT
);
CREATE INDEX IF NOT EXISTS ww_peace_offers_to_status ON ww_peace_offers(to_country,status);
CREATE TABLE IF NOT EXISTS ww_peace_treaties (
    id BIGSERIAL PRIMARY KEY,
    country_a TEXT NOT NULL,
    country_b TEXT NOT NULL,
    terms TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    signed_at TEXT NOT NULL,
    ended_at TEXT
);
CREATE INDEX IF NOT EXISTS ww_peace_treaties_country_a ON ww_peace_treaties(country_a,status);
CREATE INDEX IF NOT EXISTS ww_peace_treaties_country_b ON ww_peace_treaties(country_b,status);

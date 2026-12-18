-- In-game country alliances. No messenger group reservation and no wallet.
CREATE TABLE IF NOT EXISTS ww_alliances (
    id BIGSERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    founder_country TEXT NOT NULL,
    founder_player_id BIGINT NOT NULL,
    max_members INTEGER NOT NULL DEFAULT 20,
    treasury_cap DOUBLE PRECISION NOT NULL DEFAULT 100000000,
    treasury DOUBLE PRECISION NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL,
    dissolved_at TEXT
);
CREATE TABLE IF NOT EXISTS ww_alliance_members (
    alliance_id BIGINT NOT NULL,
    country_code TEXT NOT NULL,
    player_id BIGINT NOT NULL,
    role TEXT NOT NULL DEFAULT 'member',
    joined_at TEXT NOT NULL,
    PRIMARY KEY(alliance_id,country_code)
);
CREATE UNIQUE INDEX IF NOT EXISTS ww_alliance_one_per_country
    ON ww_alliance_members(country_code);
CREATE UNIQUE INDEX IF NOT EXISTS ww_alliance_one_per_player
    ON ww_alliance_members(player_id);
CREATE TABLE IF NOT EXISTS ww_alliance_transactions (
    id BIGSERIAL PRIMARY KEY,
    alliance_id BIGINT NOT NULL,
    kind TEXT NOT NULL,
    amount DOUBLE PRECISION NOT NULL DEFAULT 0,
    actor_player_id BIGINT,
    country_code TEXT,
    note TEXT,
    created_at TEXT NOT NULL
);

-- Safe in-game store. Country treasury only; no wallet or legendary tables.
CREATE TABLE IF NOT EXISTS shop_catalog (
    item_code TEXT PRIMARY KEY,
    category TEXT NOT NULL,
    name_fa TEXT NOT NULL,
    description_fa TEXT NOT NULL,
    unit_price DOUBLE PRECISION NOT NULL,
    max_per_order INTEGER NOT NULL DEFAULT 50
);
CREATE TABLE IF NOT EXISTS cart_items (
    player_id BIGINT NOT NULL,
    item_code TEXT NOT NULL,
    quantity DOUBLE PRECISION NOT NULL DEFAULT 0,
    updated_at TEXT,
    PRIMARY KEY (player_id,item_code)
);
CREATE TABLE IF NOT EXISTS country_buildings (
    id BIGSERIAL PRIMARY KEY,
    country_code TEXT NOT NULL,
    building_code TEXT NOT NULL,
    level INTEGER NOT NULL DEFAULT 1,
    built_at TEXT NOT NULL,
    last_produced_at TEXT,
    active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS activity_log (
    id BIGSERIAL PRIMARY KEY,
    country_code TEXT,
    player_id BIGINT,
    game_date TEXT,
    real_time TEXT NOT NULL,
    kind TEXT NOT NULL,
    summary TEXT NOT NULL,
    meta_json TEXT
);

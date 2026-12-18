-- Safe resource trade only. No weapons, legendary items, shop wallet or paid-store tables.
CREATE TABLE IF NOT EXISTS inventory_items (
    country_code TEXT NOT NULL,
    item_code TEXT NOT NULL,
    quantity DOUBLE PRECISION NOT NULL DEFAULT 0,
    updated_at TEXT,
    PRIMARY KEY (country_code, item_code)
);
CREATE TABLE IF NOT EXISTS trade_offers (
    id BIGSERIAL PRIMARY KEY,
    from_country TEXT NOT NULL,
    to_country TEXT NOT NULL,
    resource_code TEXT NOT NULL,
    quantity DOUBLE PRECISION NOT NULL,
    total_price DOUBLE PRECISION NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL,
    resolved_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_trade_offers_from ON trade_offers(from_country,status);
CREATE INDEX IF NOT EXISTS idx_trade_offers_to ON trade_offers(to_country,status);

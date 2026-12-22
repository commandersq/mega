-- Isolate forced membership by messenger. Legacy entries remain Bale-only.
ALTER TABLE ng_forced_chats
    ADD COLUMN IF NOT EXISTS platform TEXT NOT NULL DEFAULT 'bale';

CREATE INDEX IF NOT EXISTS idx_ng_forced_chats_platform_active
    ON ng_forced_chats(platform, active, id);

CREATE TABLE IF NOT EXISTS ng_membership_platform_cfg (
    platform TEXT PRIMARY KEY,
    force_enabled INTEGER NOT NULL DEFAULT 0
);

INSERT INTO ng_membership_platform_cfg(platform, force_enabled)
VALUES ('bale',0), ('telegram',0), ('rubika',0), ('splus',0)
ON CONFLICT(platform) DO NOTHING;

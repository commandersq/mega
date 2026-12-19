-- Cross-platform support tickets; no wallet or player cash tables.
CREATE TABLE IF NOT EXISTS ww_support_tickets (
    id BIGSERIAL PRIMARY KEY,
    platform TEXT NOT NULL,
    player_id BIGINT NOT NULL,
    external_user_id TEXT NOT NULL,
    subject TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    closed_at TEXT
);
CREATE INDEX IF NOT EXISTS ww_support_tickets_player ON ww_support_tickets(player_id,status);
CREATE INDEX IF NOT EXISTS ww_support_tickets_platform ON ww_support_tickets(platform,status);
CREATE TABLE IF NOT EXISTS ww_ticket_messages (
    id BIGSERIAL PRIMARY KEY,
    ticket_id BIGINT NOT NULL,
    platform TEXT NOT NULL,
    player_id BIGINT NOT NULL,
    sender_role TEXT NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ww_ticket_messages_ticket ON ww_ticket_messages(ticket_id,id);

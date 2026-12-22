-- Widen all player/user identity columns so Telegram IDs and namespaced IDs fit.
-- This is an in-place type widening only: no rows are deleted or rewritten semantically.
DO $$
DECLARE
    item RECORD;
BEGIN
    FOR item IN
        SELECT table_name, column_name
        FROM information_schema.columns
        WHERE table_schema = current_schema()
          AND data_type = 'integer'
          AND column_name IN (
              'player_id',
              'owner_player_id',
              'actor_player_id',
              'founder_player_id',
              'actor_id',
              'reviewer_id',
              'reviewed_by',
              'referrer_id',
              'added_by'
          )
    LOOP
        EXECUTE format(
            'ALTER TABLE %I ALTER COLUMN %I TYPE BIGINT USING %I::BIGINT',
            item.table_name,
            item.column_name,
            item.column_name
        );
    END LOOP;
END
$$;

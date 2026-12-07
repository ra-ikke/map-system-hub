-- Test-only writer gate. Both fixture publishers must enter through this gate.
CREATE TABLE rehearsal_writer_gate (
    guild_id bigint NOT NULL,
    category text NOT NULL,
    owner text NOT NULL CHECK (owner IN ('legacy', 'hub', 'paused')),
    epoch bigint NOT NULL CHECK (epoch > 0),
    PRIMARY KEY (guild_id, category)
);

CREATE FUNCTION rehearsal_switch(
    p_guild bigint, p_category text, p_expected_epoch bigint, p_target text, p_shadow jsonb
) RETURNS text LANGUAGE plpgsql AS $$
DECLARE
    gate rehearsal_writer_gate%ROWTYPE;
    candidate jsonb;
BEGIN
    SELECT * INTO STRICT gate FROM rehearsal_writer_gate
        WHERE guild_id = p_guild AND category = p_category FOR UPDATE;
    IF gate.epoch IS DISTINCT FROM p_expected_epoch THEN
        RETURN 'stale_epoch';
    END IF;
    IF p_target = 'paused' AND gate.owner <> 'paused' THEN
        UPDATE rehearsal_writer_gate SET owner = 'paused', epoch = epoch + 1
            WHERE guild_id = p_guild AND category = p_category;
        RETURN 'paused';
    END IF;
    IF gate.owner <> 'paused' OR p_target IS NULL OR p_target NOT IN ('legacy', 'hub') THEN
        RETURN 'invalid_transition';
    END IF;

    IF EXISTS (
        SELECT FROM publication JOIN managed_session session ON session.id = publication.session_id
        WHERE session.guild_id = p_guild AND session.category = p_category AND publication.status <> 'completed'
    ) THEN
        RETURN 'unresolved_publication';
    END IF;

    SELECT jsonb_build_object(
        'category', session.category, 'sessionNo', session.session_no, 'threadId', session.thread_id,
        'maps', projection.maps, 'limitPerUser', projection.limit_per_user
    ) INTO candidate
    FROM http_active_session active
    JOIN http_session_projection projection USING (guild_id, category, session_no)
    JOIN managed_session session USING (guild_id, category, session_no)
    WHERE active.guild_id = p_guild AND active.category = p_category AND active.is_open
    FOR SHARE OF active, projection, session;

    IF candidate IS NULL OR candidate IS DISTINCT FROM p_shadow THEN
        RETURN 'shadow_mismatch';
    END IF;
    UPDATE rehearsal_writer_gate SET owner = p_target, epoch = epoch + 1
        WHERE guild_id = p_guild AND category = p_category;
    RETURN 'activated';
END;
$$;

CREATE FUNCTION rehearsal_claim(
    p_guild bigint, p_category text, p_writer text, p_epoch bigint,
    p_session_no integer, p_stage text, p_digest text
) RETURNS TABLE (outcome text, token uuid, response jsonb) LANGUAGE plpgsql AS $$
DECLARE
    gate rehearsal_writer_gate%ROWTYPE;
    managed_id bigint;
BEGIN
    SELECT * INTO STRICT gate FROM rehearsal_writer_gate
        WHERE guild_id = p_guild AND category = p_category FOR UPDATE;
    IF gate.owner = 'paused' OR gate.owner IS DISTINCT FROM p_writer OR gate.epoch IS DISTINCT FROM p_epoch THEN
        RETURN QUERY SELECT 'writer_fenced', NULL::uuid, NULL::jsonb;
        RETURN;
    END IF;
    SELECT id INTO managed_id FROM managed_session
        WHERE guild_id = p_guild AND category = p_category AND session_no = p_session_no;
    IF managed_id IS NULL THEN
        RETURN QUERY SELECT 'unknown_session', NULL::uuid, NULL::jsonb;
        RETURN;
    END IF;
    RETURN QUERY SELECT * FROM claim_publication(managed_id, p_stage, p_digest);
END;
$$;

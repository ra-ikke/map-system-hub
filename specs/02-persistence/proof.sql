CREATE TABLE managed_session (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    guild_id bigint NOT NULL CHECK (guild_id > 0),
    category text NOT NULL CHECK (category <> ''),
    session_no integer NOT NULL CHECK (session_no > 0),
    channel_id bigint NOT NULL CHECK (channel_id > 0),
    thread_id bigint NOT NULL CHECK (thread_id > 0),
    panel_message_id bigint NOT NULL CHECK (panel_message_id > 0),
    locked boolean NOT NULL,
    archived boolean NOT NULL,
    UNIQUE (guild_id, category, session_no)
);

CREATE TABLE publication (
    session_id bigint NOT NULL REFERENCES managed_session(id),
    stage text NOT NULL CHECK (stage IN ('direct', 'votecrew_queue', 'votecrew_final')),
    intent_digest text NOT NULL CHECK (intent_digest ~ '^[0-9a-f]{64}$'),
    claim_id uuid NOT NULL DEFAULT gen_random_uuid(),
    status text NOT NULL DEFAULT 'claimed',
    message_id bigint CHECK (message_id > 0),
    result jsonb,
    PRIMARY KEY (session_id, stage),
    CHECK (
        (status IN ('claimed', 'ambiguous') AND message_id IS NULL AND result IS NULL)
        OR (status = 'completed' AND message_id IS NOT NULL AND result IS NOT NULL)
    )
);

-- Call in a READ COMMITTED transaction and commit before dispatch.
CREATE FUNCTION claim_publication(p_session bigint, p_stage text, p_digest text)
RETURNS TABLE (outcome text, token uuid, response jsonb)
LANGUAGE plpgsql AS $$
DECLARE
    operation publication%ROWTYPE;
BEGIN
    INSERT INTO publication (session_id, stage, intent_digest)
    VALUES (p_session, p_stage, p_digest)
    ON CONFLICT (session_id, stage) DO NOTHING
    RETURNING * INTO operation;

    IF FOUND THEN
        RETURN QUERY SELECT 'claimed', operation.claim_id, NULL::jsonb;
        RETURN;
    END IF;

    SELECT * INTO STRICT operation
    FROM publication WHERE session_id = p_session AND stage = p_stage;
    RETURN QUERY SELECT
        CASE
            WHEN operation.intent_digest <> p_digest THEN 'conflict'
            WHEN operation.status = 'completed' THEN 'replay'
            ELSE 'reconcile'
        END,
        NULL::uuid,
        CASE WHEN operation.intent_digest = p_digest THEN operation.result END;
END;
$$;

CREATE FUNCTION mark_ambiguous(p_session bigint, p_stage text, p_token uuid)
RETURNS boolean LANGUAGE sql AS $$
    WITH changed AS (
        UPDATE publication SET status = 'ambiguous'
        WHERE session_id = p_session AND stage = p_stage
          AND claim_id = p_token AND status = 'claimed'
        RETURNING 1
    )
    SELECT EXISTS (SELECT FROM changed);
$$;

-- Only a trusted adapter may supply independently verified evidence.
CREATE FUNCTION complete_publication(
    p_session bigint, p_stage text, p_token uuid, p_message bigint, p_result jsonb
)
RETURNS boolean LANGUAGE sql AS $$
    WITH changed AS (
        UPDATE publication SET status = 'completed', message_id = p_message, result = p_result
        WHERE session_id = p_session AND stage = p_stage
          AND claim_id = p_token AND status IN ('claimed', 'ambiguous')
          AND p_message > 0 AND jsonb_typeof(p_result) = 'object'
        RETURNING 1
    )
    SELECT EXISTS (SELECT FROM changed);
$$;

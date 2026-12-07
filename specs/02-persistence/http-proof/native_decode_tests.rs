use serde_json::{from_value, json};

#[test]
fn session_snowflake_keeps_every_digit() {
    let mut wire = json!({
        "category": "P4", "threadId": 9007199254740993u64,
        "collectedAt": "fixture", "limitPerUser": 3, "maps": [
            {"submitter": "Mapper", "mapCode": "@123456", "ignored": true, "reason": "duplicate"}
        ]
    });
    let session = from_value::<SessionApiSuccess>(wire.clone()).unwrap();
    assert_eq!(session.thread_id, "9007199254740993");
    assert_eq!(session.maps[0].reason.as_deref(), Some("duplicate"));
    wire["threadId"] = json!("9007199254740993");
    assert_eq!(
        from_value::<SessionApiSuccess>(wire).unwrap().thread_id,
        "9007199254740993"
    );
    let error = from_value::<SessionApiError>(json!({
        "error": "thread_not_accessible", "threadId": 9007199254740993u64
    })).unwrap();
    assert_eq!(error.thread_id.as_deref(), Some("9007199254740993"));
}

#[test]
fn discussion_accepts_requester_snowflake_but_rejects_numeric_thread_id() {
    let mut wire = json!({
        "ok": true, "threadId": 31,
        "requestedBy": {"id": 9007199254740993u64, "name": "Fixture", "username": "fixture"}
    });
    let error = from_value::<CreateDiscussionSuccess>(wire.clone()).unwrap_err();
    assert!(error.to_string().contains("expected a string"), "{error}");
    wire["threadId"] = json!("31");
    let discussion = from_value::<CreateDiscussionSuccess>(wire).unwrap();
    assert_eq!(discussion.thread_id.as_deref(), Some("31"));
    assert_eq!(discussion.requested_by.unwrap().id, "9007199254740993");
}

#[test]
fn auth_error_requires_ok() {
    let error = from_value::<AuthResponseIn>(json!({"error": "invalid_token"})).unwrap_err();
    assert!(error.to_string().contains("missing field `ok`"), "{error}");
    let failure = from_value::<AuthResponseIn>(json!({
        "ok": false, "error": "invalid_token"
    })).unwrap();
    assert!(!failure.ok);
    assert_eq!(failure.error.as_deref(), Some("invalid_token"));
}

#[test]
fn auth_success_requires_avatar_string_and_accepts_numeric_role_ids() {
    let mut wire = json!({
        "ok": true, "token": "fixture-token",
        "user": {"id": 7, "name": "Fixture", "username": "fixture", "avatar": null,
                 "roles": [{"id": 17, "name": "MapCrew"}]},
        "record": {"created_at": "fixture", "guild_id": 11}
    });
    let error = from_value::<AuthResponseIn>(wire.clone()).unwrap_err();
    assert!(error.to_string().contains("expected a string"), "{error}");
    wire["user"]["avatar"] = json!("https://example.invalid/avatar.png");
    let login = from_value::<AuthResponseIn>(wire).unwrap();
    assert_eq!(login.user.unwrap().roles[0].id, "17");
    assert_eq!(login.record.unwrap().guild_id, "11");
}

#[test]
fn live_map_category_requires_a_string() {
    let mut wire = json!({
        "status": "received", "content": {"map": "@123456", "author": "Mapper",
                                          "category": null, "xml": "<C/>"}
    });
    let error = from_value::<LiveMapInfoResponse>(wire.clone()).unwrap_err();
    assert!(error.to_string().contains("expected a string"), "{error}");
    wire["content"]["category"] = json!("P4");
    let map = from_value::<LiveMapInfoResponse>(wire).unwrap();
    assert_eq!(map.content.category, "P4");
}

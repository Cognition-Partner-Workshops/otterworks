//! Cross-user authorization tests for the by-ID file and folder handlers.
//!
//! The handlers run against an in-process DynamoDB stand-in that serves one
//! file and one folder owned by Alice, one folder owned by Mallory, and a
//! viewer share of Alice's file for Bob. It records every write it receives,
//! so a test can assert that a rejected request changed nothing.

use std::sync::{Arc, Mutex};

use actix_web::http::StatusCode;
use actix_web::{test, web, App, HttpRequest, HttpResponse, HttpServer};
use aws_sdk_dynamodb::config::{BehaviorVersion, Credentials, Region};
use serde_json::{json, Value};

use super::configure_api;
use crate::config::{AwsConfig, SnsConfig};
use crate::events::EventPublisher;
use crate::metadata::MetadataClient;
use crate::storage::S3Client;

const ALICE: &str = "11111111-1111-4111-8111-111111111111";
const BOB: &str = "22222222-2222-4222-8222-222222222222";
const MALLORY: &str = "33333333-3333-4333-8333-333333333333";
const ALICE_FILE: &str = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const ALICE_FOLDER: &str = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";
const MALLORY_FOLDER: &str = "cccccccc-cccc-4ccc-8ccc-cccccccccccc";
const BOB_SHARE: &str = "dddddddd-dddd-4ddd-8ddd-dddddddddddd";
const NOW: &str = "2026-01-01T00:00:00+00:00";

type Writes = Arc<Mutex<Vec<Value>>>;

fn folder_item(id: &str, owner: &str) -> Value {
    json!({
        "id": {"S": id}, "name": {"S": "Contracts"}, "owner_id": {"S": owner},
        "created_at": {"S": NOW}, "updated_at": {"S": NOW},
    })
}

async fn fake_dynamo(
    req: HttpRequest,
    body: web::Bytes,
    writes: web::Data<Writes>,
) -> HttpResponse {
    let target = req
        .headers()
        .get("x-amz-target")
        .and_then(|v| v.to_str().ok())
        .unwrap_or_default()
        .rsplit('.')
        .next()
        .unwrap_or_default()
        .to_string();
    let body: Value = serde_json::from_slice(&body).unwrap_or(Value::Null);
    let table = body["TableName"].as_str().unwrap_or_default();
    let key = body["Key"]["id"]["S"].as_str().unwrap_or_default();

    let response = match target.as_str() {
        "GetItem" if table == "files" && key == ALICE_FILE => json!({"Item": {
            "id": {"S": ALICE_FILE}, "name": {"S": "contract.pdf"},
            "mime_type": {"S": "application/pdf"}, "size_bytes": {"N": "42"},
            "s3_key": {"S": format!("files/{ALICE}/{ALICE_FILE}")},
            "owner_id": {"S": ALICE}, "version": {"N": "1"}, "is_trashed": {"BOOL": false},
            "created_at": {"S": NOW}, "updated_at": {"S": NOW},
        }}),
        "GetItem" if table == "folders" && key == ALICE_FOLDER => {
            json!({"Item": folder_item(ALICE_FOLDER, ALICE)})
        }
        "GetItem" if table == "folders" && key == MALLORY_FOLDER => {
            json!({"Item": folder_item(MALLORY_FOLDER, MALLORY)})
        }
        "GetItem" => json!({}),
        "Scan" if table == "shares" => {
            let values = &body["ExpressionAttributeValues"];
            let for_file = values[":fid"]["S"] == ALICE_FILE;
            let for_user = values[":uid"].is_null() || values[":uid"]["S"] == BOB;
            let items = if for_file && for_user {
                vec![json!({
                    "id": {"S": BOB_SHARE}, "file_id": {"S": ALICE_FILE},
                    "shared_with": {"S": BOB}, "permission": {"S": "viewer"},
                    "shared_by": {"S": ALICE}, "created_at": {"S": NOW},
                })]
            } else {
                vec![]
            };
            json!({"Count": items.len(), "ScannedCount": items.len(), "Items": items})
        }
        "Scan" | "Query" => json!({"Count": 0, "ScannedCount": 0, "Items": []}),
        _ => {
            writes
                .lock()
                .unwrap()
                .push(json!({"op": target, "table": table, "body": body}));
            json!({})
        }
    };

    HttpResponse::Ok()
        .content_type("application/x-amz-json-1.0")
        .body(response.to_string())
}

struct Backend {
    meta: web::Data<MetadataClient>,
    s3: web::Data<S3Client>,
    events: web::Data<EventPublisher>,
    writes: Writes,
}

impl Backend {
    async fn start() -> Self {
        let writes: Writes = Arc::default();
        let data = web::Data::new(writes.clone());
        let server = HttpServer::new(move || {
            App::new()
                .app_data(data.clone())
                .default_service(web::to(fake_dynamo))
        })
        .workers(1)
        .bind(("127.0.0.1", 0))
        .unwrap();
        let endpoint = format!("http://{}", server.addrs()[0]);
        actix_rt::spawn(server.run());

        let credentials = Credentials::new("test", "test", None, None, "static");
        let dynamo = aws_sdk_dynamodb::Config::builder()
            .behavior_version(BehaviorVersion::latest())
            .region(Region::new("us-east-1"))
            .endpoint_url(&endpoint)
            .credentials_provider(credentials.clone())
            .build();
        let s3 = aws_sdk_s3::Config::builder()
            .behavior_version(BehaviorVersion::latest())
            .region(Region::new("us-east-1"))
            .endpoint_url(&endpoint)
            .credentials_provider(credentials)
            .force_path_style(true)
            .build();
        let aws = AwsConfig {
            region: "us-east-1".into(),
            endpoint_url: Some(endpoint),
            s3_bucket: "bucket".into(),
            dynamodb_table: "files".into(),
            dynamodb_folders_table: "folders".into(),
            dynamodb_versions_table: "versions".into(),
            dynamodb_shares_table: "shares".into(),
        };

        Self {
            meta: web::Data::new(MetadataClient {
                client: aws_sdk_dynamodb::Client::from_conf(dynamo),
                files_table: aws.dynamodb_table.clone(),
                folders_table: aws.dynamodb_folders_table.clone(),
                versions_table: aws.dynamodb_versions_table.clone(),
                shares_table: aws.dynamodb_shares_table.clone(),
            }),
            s3: web::Data::new(S3Client {
                client: aws_sdk_s3::Client::from_conf(s3),
                bucket: aws.s3_bucket.clone(),
            }),
            events: web::Data::new(EventPublisher::new(&SnsConfig { topic_arn: None }, &aws).await),
            writes,
        }
    }

    /// Send one request as `caller` (or with no identity) and return status + JSON body.
    async fn call(
        &self,
        method: &str,
        path: &str,
        caller: Option<&str>,
        body: Option<Value>,
    ) -> (StatusCode, Value) {
        let app = test::init_service(
            App::new()
                .app_data(self.meta.clone())
                .app_data(self.s3.clone())
                .app_data(self.events.clone())
                .configure(configure_api),
        )
        .await;
        let mut req = test::TestRequest::default()
            .method(method.parse().unwrap())
            .uri(path);
        if let Some(id) = caller {
            req = req.insert_header(("X-User-ID", id));
        }
        if let Some(json) = body {
            req = req.set_json(json);
        }
        let resp = test::call_service(&app, req.to_request()).await;
        let status = resp.status();
        let bytes = test::read_body(resp).await;
        (
            status,
            serde_json::from_slice(&bytes).unwrap_or(Value::Null),
        )
    }

    fn writes(&self) -> Vec<Value> {
        self.writes.lock().unwrap().clone()
    }
}

type Request = (&'static str, String, Option<Value>);

/// Every by-ID request an attacker could send at Alice's file and folder.
fn requests_on_alices_records() -> Vec<Request> {
    let file = format!("/api/v1/files/{ALICE_FILE}");
    let folder = format!("/api/v1/folders/{ALICE_FOLDER}");
    vec![
        ("GET", file.clone(), None),
        ("DELETE", file.clone(), None),
        ("GET", format!("{file}/download"), None),
        (
            "PUT",
            format!("{file}/move"),
            Some(json!({"folder_id": null})),
        ),
        (
            "PATCH",
            format!("{file}/rename"),
            Some(json!({"name": "pwned"})),
        ),
        ("GET", format!("{file}/versions"), None),
        ("POST", format!("{file}/trash"), None),
        ("POST", format!("{file}/restore"), None),
        (
            "POST",
            format!("{file}/share"),
            Some(json!({"shared_with": MALLORY, "permission": "editor"})),
        ),
        ("DELETE", format!("{file}/share/{BOB}"), None),
        ("GET", folder.clone(), None),
        ("PUT", folder.clone(), Some(json!({"name": "pwned"}))),
        ("DELETE", folder, None),
    ]
}

#[actix_rt::test]
async fn by_id_routes_require_caller_identity() {
    let backend = Backend::start().await;
    for (method, path, body) in requests_on_alices_records() {
        let (status, _) = backend.call(method, &path, None, body).await;
        assert_eq!(status, StatusCode::UNAUTHORIZED, "{method} {path}");
    }
    let (status, _) = backend
        .call("POST", "/api/v1/folders", None, Some(json!({"name": "x"})))
        .await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);
    assert!(backend.writes().is_empty());
}

#[actix_rt::test]
async fn other_user_gets_404_on_every_by_id_route() {
    let backend = Backend::start().await;
    for (method, path, body) in requests_on_alices_records() {
        let (status, _) = backend.call(method, &path, Some(MALLORY), body).await;
        assert_eq!(status, StatusCode::NOT_FOUND, "{method} {path}");
    }
    assert!(backend.writes().is_empty(), "{:?}", backend.writes());
}

#[actix_rt::test]
async fn denied_response_matches_missing_record() {
    let backend = Backend::start().await;
    let missing = "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee";
    let (_, denied) = backend
        .call(
            "GET",
            &format!("/api/v1/files/{ALICE_FILE}"),
            Some(MALLORY),
            None,
        )
        .await;
    let (status, absent) = backend
        .call(
            "GET",
            &format!("/api/v1/files/{missing}"),
            Some(MALLORY),
            None,
        )
        .await;
    assert_eq!(status, StatusCode::NOT_FOUND);
    assert_eq!(denied["error"], absent["error"]);
}

#[actix_rt::test]
async fn viewer_share_holder_can_read_but_not_change() {
    let backend = Backend::start().await;
    let file = format!("/api/v1/files/{ALICE_FILE}");

    let (status, detail) = backend.call("GET", &file, Some(BOB), None).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(detail["shared_with"].as_array().unwrap().len(), 1);
    let (status, download) = backend
        .call("GET", &format!("{file}/download"), Some(BOB), None)
        .await;
    assert_eq!(status, StatusCode::OK);
    assert!(download["url"].as_str().unwrap().contains(ALICE_FILE));
    let (status, _) = backend
        .call("GET", &format!("{file}/versions"), Some(BOB), None)
        .await;
    assert_eq!(status, StatusCode::OK);

    let changes: Vec<Request> = vec![
        ("DELETE", file.clone(), None),
        (
            "PUT",
            format!("{file}/move"),
            Some(json!({"folder_id": null})),
        ),
        (
            "PATCH",
            format!("{file}/rename"),
            Some(json!({"name": "pwned"})),
        ),
        ("POST", format!("{file}/trash"), None),
        ("POST", format!("{file}/restore"), None),
        (
            "POST",
            format!("{file}/share"),
            Some(json!({"shared_with": BOB, "permission": "editor", "shared_by": ALICE})),
        ),
        ("DELETE", format!("{file}/share/{BOB}"), None),
    ];
    for (method, path, body) in changes {
        let (status, _) = backend.call(method, &path, Some(BOB), body).await;
        assert_eq!(status, StatusCode::NOT_FOUND, "{method} {path}");
    }
    assert!(backend.writes().is_empty(), "{:?}", backend.writes());
}

#[actix_rt::test]
async fn owner_keeps_full_access() {
    let backend = Backend::start().await;
    let file = format!("/api/v1/files/{ALICE_FILE}");
    let folder = format!("/api/v1/folders/{ALICE_FOLDER}");

    let (status, _) = backend.call("GET", &file, Some(ALICE), None).await;
    assert_eq!(status, StatusCode::OK);
    let (status, _) = backend
        .call(
            "PATCH",
            &format!("{file}/rename"),
            Some(ALICE),
            Some(json!({"name": "renamed.pdf"})),
        )
        .await;
    assert_eq!(status, StatusCode::OK);
    let (status, _) = backend
        .call(
            "PUT",
            &format!("{file}/move"),
            Some(ALICE),
            Some(json!({"folder_id": ALICE_FOLDER})),
        )
        .await;
    assert_eq!(status, StatusCode::OK);
    let (status, _) = backend.call("GET", &folder, Some(ALICE), None).await;
    assert_eq!(status, StatusCode::OK);
    let (status, _) = backend.call("DELETE", &file, Some(ALICE), None).await;
    assert_eq!(status, StatusCode::NO_CONTENT);
}

#[actix_rt::test]
async fn share_records_the_caller_as_shared_by() {
    let backend = Backend::start().await;
    let share = format!("/api/v1/files/{ALICE_FILE}/share");

    let (status, _) = backend
        .call(
            "POST",
            &share,
            Some(ALICE),
            Some(json!({"shared_with": MALLORY, "permission": "viewer", "shared_by": BOB})),
        )
        .await;
    assert_eq!(status, StatusCode::FORBIDDEN);
    assert!(backend.writes().is_empty());

    let (status, body) = backend
        .call(
            "POST",
            &share,
            Some(ALICE),
            Some(json!({"shared_with": MALLORY, "permission": "viewer"})),
        )
        .await;
    assert_eq!(status, StatusCode::CREATED);
    assert_eq!(body["share"]["shared_by"], ALICE);
}

#[actix_rt::test]
async fn folder_owner_is_the_caller_not_the_body() {
    let backend = Backend::start().await;

    let (status, _) = backend
        .call(
            "POST",
            "/api/v1/folders",
            Some(MALLORY),
            Some(json!({"name": "Shared invoices - upload here", "owner_id": ALICE})),
        )
        .await;
    assert_eq!(status, StatusCode::FORBIDDEN);

    let (status, _) = backend
        .call(
            "POST",
            "/api/v1/folders",
            Some(MALLORY),
            Some(json!({"name": "nested", "parent_id": ALICE_FOLDER})),
        )
        .await;
    assert_eq!(status, StatusCode::NOT_FOUND);
    assert!(backend.writes().is_empty());

    let (status, folder) = backend
        .call(
            "POST",
            "/api/v1/folders",
            Some(MALLORY),
            Some(json!({"name": "mine", "parent_id": MALLORY_FOLDER})),
        )
        .await;
    assert_eq!(status, StatusCode::CREATED);
    assert_eq!(folder["owner_id"], MALLORY);
    let writes = backend.writes();
    assert_eq!(writes.len(), 1);
    assert_eq!(writes[0]["body"]["Item"]["owner_id"]["S"], MALLORY);
}

#[actix_rt::test]
async fn destination_folder_must_belong_to_caller() {
    let backend = Backend::start().await;

    let (status, _) = backend
        .call(
            "PUT",
            &format!("/api/v1/files/{ALICE_FILE}/move"),
            Some(ALICE),
            Some(json!({"folder_id": MALLORY_FOLDER})),
        )
        .await;
    assert_eq!(status, StatusCode::NOT_FOUND);

    let (status, _) = backend
        .call(
            "PUT",
            &format!("/api/v1/folders/{ALICE_FOLDER}"),
            Some(ALICE),
            Some(json!({"parent_id": MALLORY_FOLDER})),
        )
        .await;
    assert_eq!(status, StatusCode::NOT_FOUND);
    assert!(backend.writes().is_empty());
}

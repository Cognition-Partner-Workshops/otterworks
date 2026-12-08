use aws_config::provider_config::ProviderConfig;
use aws_config::web_identity_token::{StaticConfiguration, WebIdentityTokenCredentialsProvider};
use aws_sdk_s3::presigning::PresigningConfig;
use bytes::Bytes;
use std::time::Duration;

use crate::config::AwsConfig;
use crate::errors::ServiceError;

/// S3 client for file blob operations.
#[derive(Clone)]
pub struct S3Client {
    pub client: aws_sdk_s3::Client,
    pub bucket: String,
    /// Bucket the tenant used before `bucket`; files without a recorded bucket may still live there.
    pub legacy: Option<LegacyStore>,
}

/// The previous bucket, reached with the role that owns it rather than a grant
/// to the current role.
#[derive(Clone)]
pub struct LegacyStore {
    pub client: aws_sdk_s3::Client,
    pub bucket: String,
    /// Result of the startup check; `--check-legacy-bucket` exits with it.
    pub reachable: bool,
}

impl LegacyStore {
    /// Checks the legacy role and bucket once at startup. A failure is logged
    /// but never blocks the current bucket: only older uploads stay unreachable.
    /// `deploy-tenant.sh` runs the same check before a switch to refuse one that
    /// would strand older uploads.
    async fn connect(
        config: &AwsConfig,
        aws_config: &aws_config::SdkConfig,
        bucket: String,
    ) -> Self {
        let client = legacy_client(config, aws_config)
            .unwrap_or_else(|e| panic!("invalid legacy bucket config: {e}"));
        let reachable = match client.head_bucket().bucket(&bucket).send().await {
            Ok(_) => {
                tracing::info!(bucket = %bucket, "legacy bucket reachable");
                true
            }
            Err(e) => {
                tracing::error!(
                    bucket = %bucket,
                    error = %e,
                    "legacy bucket unreachable; older uploads in it cannot be opened"
                );
                false
            }
        };
        Self {
            client,
            bucket,
            reachable,
        }
    }
}

impl S3Client {
    pub async fn new(config: &AwsConfig) -> Self {
        let mut aws_config_builder = aws_config::defaults(aws_config::BehaviorVersion::latest())
            .region(aws_config::Region::new(config.region.clone()));

        if let Some(endpoint) = &config.endpoint_url {
            aws_config_builder = aws_config_builder.endpoint_url(endpoint);
        }

        let aws_config = aws_config_builder.load().await;
        let s3_config = aws_sdk_s3::config::Builder::from(&aws_config)
            .force_path_style(true)
            .build();
        let client = aws_sdk_s3::Client::from_conf(s3_config);
        let legacy = match config.s3_legacy_bucket.clone() {
            Some(bucket) => Some(LegacyStore::connect(config, &aws_config, bucket).await),
            None => None,
        };

        Self {
            client,
            bucket: config.s3_bucket.clone(),
            legacy,
        }
    }

    /// Client for the bucket that holds a file's object.
    pub async fn for_file(
        &self,
        recorded: Option<&str>,
        key: &str,
    ) -> Result<S3Client, ServiceError> {
        let legacy_bucket = self.legacy.as_ref().map(|l| l.bucket.as_str());
        let in_current = match (recorded, legacy_bucket) {
            (None, Some(_)) => self.object_exists(key).await?,
            _ => true,
        };
        let bucket = resolve_bucket(recorded, &self.bucket, legacy_bucket, in_current);
        let client = match &self.legacy {
            Some(legacy) if legacy.bucket == bucket && bucket != self.bucket => {
                legacy.client.clone()
            }
            _ => self.client.clone(),
        };
        Ok(S3Client {
            client,
            bucket,
            legacy: None,
        })
    }

    async fn object_exists(&self, key: &str) -> Result<bool, ServiceError> {
        match self
            .client
            .head_object()
            .bucket(&self.bucket)
            .key(key)
            .send()
            .await
        {
            Ok(_) => Ok(true),
            Err(e) if e.as_service_error().is_some_and(|se| se.is_not_found()) => Ok(false),
            Err(e) => Err(ServiceError::S3Error(format!("head failed: {e}"))),
        }
    }

    /// Upload file content to S3.
    pub async fn upload_object(
        &self,
        key: &str,
        body: Bytes,
        content_type: &str,
    ) -> Result<(), ServiceError> {
        self.client
            .put_object()
            .bucket(&self.bucket)
            .key(key)
            .body(body.into())
            .content_type(content_type)
            .send()
            .await
            .map_err(|e| ServiceError::S3Error(format!("upload failed: {e}")))?;

        tracing::info!(key = %key, bucket = %self.bucket, "Uploaded object to S3");
        Ok(())
    }

    /// Download file content from S3.
    pub async fn download_object(&self, key: &str) -> Result<Bytes, ServiceError> {
        let resp = self
            .client
            .get_object()
            .bucket(&self.bucket)
            .key(key)
            .send()
            .await
            .map_err(|e| ServiceError::S3Error(format!("download failed: {e}")))?;

        let body = resp
            .body
            .collect()
            .await
            .map_err(|e| ServiceError::S3Error(format!("body read failed: {e}")))?;

        Ok(body.into_bytes())
    }

    /// Generate a presigned download URL.
    pub async fn presigned_download_url(
        &self,
        key: &str,
        expires_in_secs: u64,
    ) -> Result<String, ServiceError> {
        let presigning = PresigningConfig::expires_in(Duration::from_secs(expires_in_secs))
            .map_err(|e| ServiceError::S3Error(format!("presign config error: {e}")))?;

        let presigned = self
            .client
            .get_object()
            .bucket(&self.bucket)
            .key(key)
            .presigned(presigning)
            .await
            .map_err(|e| ServiceError::S3Error(format!("presign failed: {e}")))?;

        Ok(presigned.uri().to_string())
    }

    /// Delete an object from S3.
    pub async fn delete_object(&self, key: &str) -> Result<(), ServiceError> {
        self.client
            .delete_object()
            .bucket(&self.bucket)
            .key(key)
            .send()
            .await
            .map_err(|e| ServiceError::S3Error(format!("delete failed: {e}")))?;

        tracing::info!(key = %key, "Deleted object from S3");
        Ok(())
    }

    /// Copy an object within S3 (used for versioning).
    pub async fn copy_object(&self, source_key: &str, dest_key: &str) -> Result<(), ServiceError> {
        let copy_source = format!("{}/{}", self.bucket, source_key);
        self.client
            .copy_object()
            .bucket(&self.bucket)
            .copy_source(&copy_source)
            .key(dest_key)
            .send()
            .await
            .map_err(|e| ServiceError::S3Error(format!("copy failed: {e}")))?;

        tracing::info!(source = %source_key, dest = %dest_key, "Copied object in S3");
        Ok(())
    }
}

/// Client that assumes `S3_LEGACY_ROLE_ARN` with the pod's own IRSA token. The
/// current role has no access to the legacy bucket, so there is no fallback.
fn legacy_client(
    config: &AwsConfig,
    aws_config: &aws_config::SdkConfig,
) -> Result<aws_sdk_s3::Client, String> {
    let role_arn = config
        .s3_legacy_role_arn
        .clone()
        .ok_or("S3_LEGACY_BUCKET is set without S3_LEGACY_ROLE_ARN")?;
    let token_file = std::env::var("AWS_WEB_IDENTITY_TOKEN_FILE")
        .map_err(|_| "S3_LEGACY_ROLE_ARN needs AWS_WEB_IDENTITY_TOKEN_FILE (IRSA)")?;
    let provider = WebIdentityTokenCredentialsProvider::builder()
        .configure(
            &ProviderConfig::default()
                .with_region(Some(aws_config::Region::new(config.region.clone()))),
        )
        .static_configuration(StaticConfiguration {
            web_identity_token_file: token_file.into(),
            role_arn,
            session_name: "file-service-legacy-bucket".into(),
        })
        .build();
    let s3_config = aws_sdk_s3::config::Builder::from(aws_config)
        .credentials_provider(provider)
        .force_path_style(true)
        .build();
    Ok(aws_sdk_s3::Client::from_conf(s3_config))
}

/// A recorded bucket wins; an unrecorded file not found in the current bucket
/// was uploaded before a bucket switch and lives in the legacy bucket.
pub fn resolve_bucket(
    recorded: Option<&str>,
    current: &str,
    legacy: Option<&str>,
    in_current: bool,
) -> String {
    match (recorded, legacy) {
        (Some(bucket), _) => bucket.into(),
        (None, Some(legacy)) if !in_current => legacy.into(),
        _ => current.into(),
    }
}

#[cfg(test)]
mod tests {
    use super::resolve_bucket;

    #[test]
    fn test_resolve_bucket_keeps_older_uploads_reachable_after_switch() {
        assert_eq!(resolve_bucket(Some("old"), "new", Some("old"), true), "old");
        assert_eq!(
            resolve_bucket(Some("new"), "new", Some("old"), false),
            "new"
        );
        assert_eq!(resolve_bucket(None, "new", Some("old"), false), "old");
        assert_eq!(resolve_bucket(None, "new", Some("old"), true), "new");
        assert_eq!(resolve_bucket(None, "new", None, false), "new");
    }
}

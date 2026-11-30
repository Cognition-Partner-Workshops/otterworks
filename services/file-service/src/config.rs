use std::env;

#[derive(Clone, Debug)]
pub struct AppConfig {
    pub server: ServerConfig,
    pub aws: AwsConfig,
    pub sns: SnsConfig,
    pub upload_readiness_mode: UploadReadinessMode,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum UploadReadinessMode {
    #[default]
    Inline,
    External,
}

impl std::str::FromStr for UploadReadinessMode {
    type Err = ();

    fn from_str(value: &str) -> Result<Self, Self::Err> {
        match value {
            "inline" => Ok(Self::Inline),
            "external" => Ok(Self::External),
            _ => Err(()),
        }
    }
}

#[derive(Clone, Debug)]
pub struct ServerConfig {
    pub port: u16,
    pub max_upload_bytes: u64,
}

#[derive(Clone, Debug)]
pub struct AwsConfig {
    pub region: String,
    pub endpoint_url: Option<String>,
    pub s3_bucket: String,
    pub s3_legacy_bucket: Option<String>,
    pub s3_legacy_role_arn: Option<String>,
    pub dynamodb_table: String,
    pub dynamodb_folders_table: String,
    pub dynamodb_versions_table: String,
    pub dynamodb_shares_table: String,
}

#[derive(Clone, Debug)]
pub struct SnsConfig {
    pub topic_arn: Option<String>,
}

impl AppConfig {
    pub fn from_env() -> Self {
        Self {
            server: ServerConfig::from_env(),
            aws: AwsConfig::from_env(),
            sns: SnsConfig::from_env(),
            upload_readiness_mode: env::var("UPLOAD_READINESS_MODE")
                .ok()
                .and_then(|value| value.parse().ok())
                .unwrap_or_default(),
        }
    }
}

impl ServerConfig {
    pub fn from_env() -> Self {
        Self {
            port: env::var("PORT")
                .unwrap_or_else(|_| "8082".into())
                .parse()
                .unwrap_or(8082),
            max_upload_bytes: env::var("MAX_UPLOAD_BYTES")
                .unwrap_or_else(|_| "104857600".into()) // 100 MB
                .parse()
                .unwrap_or(104_857_600),
        }
    }
}

impl AwsConfig {
    pub fn from_env() -> Self {
        Self {
            region: env::var("AWS_REGION").unwrap_or_else(|_| "us-east-1".into()),
            endpoint_url: env::var("AWS_ENDPOINT_URL").ok(),
            s3_bucket: env::var("S3_BUCKET").unwrap_or_else(|_| "otterworks-files".into()),
            s3_legacy_bucket: env::var("S3_LEGACY_BUCKET").ok().filter(|b| !b.is_empty()),
            s3_legacy_role_arn: env::var("S3_LEGACY_ROLE_ARN")
                .ok()
                .filter(|r| !r.is_empty()),
            dynamodb_table: env::var("DYNAMODB_TABLE")
                .unwrap_or_else(|_| "otterworks-file-metadata".into()),
            dynamodb_folders_table: env::var("DYNAMODB_FOLDERS_TABLE")
                .unwrap_or_else(|_| "otterworks-folders".into()),
            dynamodb_versions_table: env::var("DYNAMODB_VERSIONS_TABLE")
                .unwrap_or_else(|_| "otterworks-file-versions".into()),
            dynamodb_shares_table: env::var("DYNAMODB_SHARES_TABLE")
                .unwrap_or_else(|_| "otterworks-file-shares".into()),
        }
    }
}

impl SnsConfig {
    pub fn from_env() -> Self {
        Self {
            topic_arn: env::var("SNS_TOPIC_ARN").ok(),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::UploadReadinessMode;

    #[test]
    fn parses_upload_readiness_mode() {
        assert_eq!(UploadReadinessMode::default(), UploadReadinessMode::Inline);
        assert_eq!("inline".parse(), Ok(UploadReadinessMode::Inline));
        assert_eq!("external".parse(), Ok(UploadReadinessMode::External));
        assert_eq!("unknown".parse::<UploadReadinessMode>(), Err(()));
    }
}

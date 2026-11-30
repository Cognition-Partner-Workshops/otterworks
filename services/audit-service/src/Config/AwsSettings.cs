namespace OtterWorks.AuditService.Config;

public class AwsSettings
{
    public string Region { get; set; } = string.Empty;
    public string? EndpointUrl { get; set; }
    public string DynamoDbTable { get; set; } = string.Empty;
    public string S3ArchiveBucket { get; set; } = string.Empty;
    public string? SnsTopicArn { get; set; }
    public int ArchiveAfterDays { get; set; } = 90;

    public static AwsSettings LoadRequired(IConfiguration configuration)
    {
        var aws = configuration.GetSection("Aws");
        var region = Require(aws["Region"] ?? configuration["AWS_REGION"], "Aws__Region");
        var table = Require(aws["DynamoDbTable"], "Aws__DynamoDbTable");
        var bucket = Require(aws["S3ArchiveBucket"], "Aws__S3ArchiveBucket");
        var settings = aws.Get<AwsSettings>() ?? new AwsSettings();
        settings.Region = region;
        settings.DynamoDbTable = table;
        settings.S3ArchiveBucket = bucket;
        return settings;
    }

    private static string Require(string? value, string key) =>
        !string.IsNullOrWhiteSpace(value)
            ? value.Trim()
            : throw new InvalidOperationException($"{key} must be set");
}

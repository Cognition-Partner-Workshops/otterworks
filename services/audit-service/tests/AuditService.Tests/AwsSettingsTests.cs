using Microsoft.Extensions.Configuration;
using OtterWorks.AuditService.Config;

namespace OtterWorks.AuditService.Tests;

public class AwsSettingsTests
{
    [Theory]
    [InlineData("Region", null)]
    [InlineData("Region", "")]
    [InlineData("Region", "  ")]
    [InlineData("DynamoDbTable", null)]
    [InlineData("DynamoDbTable", "")]
    [InlineData("DynamoDbTable", "  ")]
    [InlineData("S3ArchiveBucket", null)]
    [InlineData("S3ArchiveBucket", "")]
    [InlineData("S3ArchiveBucket", "  ")]
    public void LoadRequired_RejectsMissingAndBlankValues(string key, string? value)
    {
        var inputs = ValidInputs();
        if (value is null)
            inputs.Remove($"Aws:{key}");
        else
            inputs[$"Aws:{key}"] = value;

        var ex = Assert.Throws<InvalidOperationException>(() => Load(inputs));

        Assert.Equal($"Aws__{key} must be set", ex.Message);
    }

    [Theory]
    [InlineData("")]
    [InlineData("  ")]
    public void LoadRequired_RejectsBlankRegionAlias(string value)
    {
        var inputs = ValidInputs();
        inputs.Remove("Aws:Region");
        inputs["AWS_REGION"] = value;

        var ex = Assert.Throws<InvalidOperationException>(() => Load(inputs));

        Assert.Equal("Aws__Region must be set", ex.Message);
    }

    [Fact]
    public void LoadRequired_AcceptsTheComposeRegionAndOptionalEndpoint()
    {
        var inputs = ValidInputs();
        inputs.Remove("Aws:Region");
        inputs["AWS_REGION"] = "us-east-1";
        inputs["Aws:EndpointUrl"] = "http://localstack:4566";

        var settings = Load(inputs);

        Assert.Equal("us-east-1", settings.Region);
        Assert.Equal("audit-events-test", settings.DynamoDbTable);
        Assert.Equal("audit-archive-test", settings.S3ArchiveBucket);
        Assert.Equal("http://localstack:4566", settings.EndpointUrl);
    }

    [Fact]
    public void LoadRequired_PrefersTheExplicitRegionAndDoesNotRequireAnEndpoint()
    {
        var inputs = ValidInputs();
        inputs["AWS_REGION"] = "us-east-1";

        var settings = Load(inputs);

        Assert.Equal("us-west-2", settings.Region);
        Assert.Null(settings.EndpointUrl);
    }

    private static AwsSettings Load(Dictionary<string, string?> values) =>
        AwsSettings.LoadRequired(new ConfigurationBuilder().AddInMemoryCollection(values).Build());

    private static Dictionary<string, string?> ValidInputs() => new()
    {
        ["Aws:Region"] = "us-west-2",
        ["Aws:DynamoDbTable"] = "audit-events-test",
        ["Aws:S3ArchiveBucket"] = "audit-archive-test",
    };
}

using Amazon.SQS;
using Amazon.SQS.Model;
using Microsoft.Extensions.Logging.Abstractions;
using Microsoft.Extensions.Options;
using Moq;
using OtterWorks.AuditService.Config;
using OtterWorks.AuditService.Models;
using OtterWorks.AuditService.Services;

namespace AuditService.Tests;

public class SnsConsumerTests
{
    private const string QueueUrl = "https://sqs.test/otterworks-audit-events-queue";

    private readonly Mock<IAmazonSQS> _mockSqs = new();
    private readonly Mock<IAuditRepository> _mockRepository = new();
    private readonly List<AuditEvent> _saved = new();
    private readonly List<string> _deletedReceipts = new();

    public SnsConsumerTests()
    {
        _mockSqs
            .Setup(s => s.GetQueueUrlAsync(It.IsAny<string>(), It.IsAny<CancellationToken>()))
            .ReturnsAsync(new GetQueueUrlResponse { QueueUrl = QueueUrl });
        _mockSqs
            .Setup(s => s.DeleteMessageAsync(It.IsAny<string>(), It.IsAny<string>(), It.IsAny<CancellationToken>()))
            .Callback<string, string, CancellationToken>((_, receipt, _) => _deletedReceipts.Add(receipt))
            .ReturnsAsync(new DeleteMessageResponse());
        _mockRepository
            .Setup(r => r.SaveEventAsync(It.IsAny<AuditEvent>()))
            .Callback<AuditEvent>(e => _saved.Add(e))
            .Returns(Task.CompletedTask);
    }

    [Fact]
    public async Task RawAuditEvent_IsSavedWithMappedFieldsAndDeleted()
    {
        var timestamp = new DateTime(2026, 1, 2, 3, 4, 5, DateTimeKind.Utc);
        var body = """
            {"userId":"user-1","action":"delete","resourceType":"document","resourceId":"doc-9",
             "details":{"reason":"cleanup"},"ipAddress":"10.0.0.1","userAgent":"Agent/1.0",
             "timestamp":"2026-01-02T03:04:05Z"}
            """;

        await RunConsumerAsync(Msg("m-1", "r-1", body));

        var saved = Assert.Single(_saved);
        Assert.Equal("m-1", saved.Id);
        Assert.Equal("user-1", saved.UserId);
        Assert.Equal("delete", saved.Action);
        Assert.Equal("document", saved.ResourceType);
        Assert.Equal("doc-9", saved.ResourceId);
        Assert.Equal("cleanup", saved.Details!["reason"]);
        Assert.Equal("10.0.0.1", saved.IpAddress);
        Assert.Equal("Agent/1.0", saved.UserAgent);
        Assert.Equal(timestamp, saved.Timestamp.ToUniversalTime());
        Assert.Equal(new[] { "r-1" }, _deletedReceipts);
    }

    [Fact]
    public async Task SnsEnvelope_IsUnwrappedBeforeProcessing()
    {
        var inner = """{"userId":"user-2","action":"update","resourceType":"file","resourceId":"f-1"}""";
        var envelope = System.Text.Json.JsonSerializer.Serialize(new { Type = "Notification", Message = inner });

        await RunConsumerAsync(Msg("m-2", "r-2", envelope));

        var saved = Assert.Single(_saved);
        Assert.Equal("user-2", saved.UserId);
        Assert.Equal("update", saved.Action);
        Assert.Equal("f-1", saved.ResourceId);
        Assert.Equal(new[] { "r-2" }, _deletedReceipts);
    }

    [Fact]
    public async Task FileSharedEvent_IsRecordedAsShareAction()
    {
        var inner = """
            {"eventType":"file_shared","fileId":"file-7","ownerId":"owner-1",
             "sharedWithUserId":"user-5","timestamp":"2026-03-04T05:06:07Z"}
            """;
        var envelope = System.Text.Json.JsonSerializer.Serialize(new { Message = inner });

        await RunConsumerAsync(Msg("m-3", "r-3", envelope));

        var saved = Assert.Single(_saved);
        Assert.Equal("m-3", saved.Id);
        Assert.Equal("owner-1", saved.UserId);
        Assert.Equal("share", saved.Action);
        Assert.Equal("file", saved.ResourceType);
        Assert.Equal("file-7", saved.ResourceId);
        Assert.Equal("user-5", saved.Details!["sharedWithUserId"]);
        Assert.Equal(new DateTime(2026, 3, 4, 5, 6, 7, DateTimeKind.Utc), saved.Timestamp.ToUniversalTime());
        Assert.Equal(new[] { "r-3" }, _deletedReceipts);
    }

    [Fact]
    public async Task EventWithMissingFields_UsesDefaults()
    {
        var before = DateTime.UtcNow;

        await RunConsumerAsync(Msg("m-4", "r-4", "{}"));

        var saved = Assert.Single(_saved);
        Assert.Equal("system", saved.UserId);
        Assert.Equal("unknown", saved.Action);
        Assert.Equal("unknown", saved.ResourceType);
        Assert.Equal(string.Empty, saved.ResourceId);
        Assert.True(saved.Timestamp >= before.AddSeconds(-1));
    }

    [Fact]
    public async Task MalformedMessage_IsSkippedAndBatchContinues()
    {
        var valid = """{"userId":"user-3","action":"create","resourceType":"folder","resourceId":"fo-1"}""";

        await RunConsumerAsync(Msg("bad", "r-bad", "not json {"), Msg("good", "r-good", valid));

        var saved = Assert.Single(_saved);
        Assert.Equal("good", saved.Id);
        Assert.Contains("r-good", _deletedReceipts);
    }

    [Fact]
    public async Task RepositoryFailure_LeavesMessageOnQueueForRetry()
    {
        _mockRepository
            .Setup(r => r.SaveEventAsync(It.IsAny<AuditEvent>()))
            .ThrowsAsync(new InvalidOperationException("dynamo down"));
        var body = """{"userId":"user-4","action":"create","resourceType":"file","resourceId":"f-2"}""";

        await RunConsumerAsync(Msg("m-6", "r-6", body));

        Assert.Empty(_deletedReceipts);
    }

    [Fact]
    public async Task MissingQueue_IsCreated()
    {
        _mockSqs
            .Setup(s => s.GetQueueUrlAsync(It.IsAny<string>(), It.IsAny<CancellationToken>()))
            .ThrowsAsync(new QueueDoesNotExistException("missing"));
        _mockSqs
            .Setup(s => s.CreateQueueAsync(It.IsAny<CreateQueueRequest>(), It.IsAny<CancellationToken>()))
            .ReturnsAsync(new CreateQueueResponse { QueueUrl = QueueUrl });

        await RunConsumerAsync();

        _mockSqs.Verify(
            s => s.CreateQueueAsync(
                It.Is<CreateQueueRequest>(r => r.QueueName == "otterworks-audit-events-queue"),
                It.IsAny<CancellationToken>()),
            Times.Once);
    }

    [Fact]
    public async Task QueueInitializationFailure_StopsWithoutPolling()
    {
        _mockSqs
            .Setup(s => s.GetQueueUrlAsync(It.IsAny<string>(), It.IsAny<CancellationToken>()))
            .ThrowsAsync(new AmazonSQSException("no credentials"));
        var consumer = CreateConsumer();

        await consumer.StartAsync(CancellationToken.None);
        await consumer.ExecuteTask!.WaitAsync(TimeSpan.FromSeconds(10));

        _mockSqs.Verify(
            s => s.ReceiveMessageAsync(It.IsAny<ReceiveMessageRequest>(), It.IsAny<CancellationToken>()),
            Times.Never);
    }

    private SnsConsumer CreateConsumer() =>
        new(_mockSqs.Object, _mockRepository.Object, Options.Create(new AwsSettings()), NullLogger<SnsConsumer>.Instance);

    private async Task RunConsumerAsync(params Message[] messages)
    {
        var batchProcessed = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var receiveCalls = 0;
        _mockSqs
            .Setup(s => s.ReceiveMessageAsync(It.IsAny<ReceiveMessageRequest>(), It.IsAny<CancellationToken>()))
            .Returns<ReceiveMessageRequest, CancellationToken>(async (request, ct) =>
            {
                Assert.Equal(QueueUrl, request.QueueUrl);
                if (Interlocked.Increment(ref receiveCalls) == 1)
                {
                    return new ReceiveMessageResponse { Messages = messages.ToList() };
                }

                batchProcessed.TrySetResult();
                await Task.Delay(Timeout.Infinite, ct);
                return new ReceiveMessageResponse { Messages = new List<Message>() };
            });

        var consumer = CreateConsumer();
        await consumer.StartAsync(CancellationToken.None);
        await batchProcessed.Task.WaitAsync(TimeSpan.FromSeconds(10));
        await consumer.StopAsync(CancellationToken.None);
    }

    private static Message Msg(string id, string receipt, string body) =>
        new() { MessageId = id, ReceiptHandle = receipt, Body = body };
}

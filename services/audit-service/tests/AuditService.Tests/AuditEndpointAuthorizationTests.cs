using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text;
using Amazon.DynamoDBv2;
using Amazon.S3;
using Amazon.SimpleNotificationService;
using Amazon.SQS;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.DependencyInjection.Extensions;
using Microsoft.IdentityModel.JsonWebTokens;
using Microsoft.IdentityModel.Tokens;
using Moq;
using OtterWorks.AuditService.Models;
using OtterWorks.AuditService.Services;

namespace AuditService.Tests;

public class AuditEndpointAuthorizationTests : IDisposable
{
    private static readonly string Secret = new('k', 64);
    private static readonly string OtherSecret = new('x', 64);

    private readonly Mock<IAuditService> _auditServiceMock = new(MockBehavior.Strict);
    private readonly WebApplicationFactory<Program> _factory;
    private readonly HttpClient _client;

    public AuditEndpointAuthorizationTests()
    {
        _factory = new WebApplicationFactory<Program>().WithWebHostBuilder(builder =>
        {
            builder.UseSetting("JWT_SECRET", Secret);
            builder.ConfigureServices(services =>
            {
                // Avoid background SQS polling and real AWS calls in endpoint authz tests.
                var snsConsumer = services.FirstOrDefault(d => d.ImplementationType == typeof(SnsConsumer));
                if (snsConsumer is not null)
                {
                    services.Remove(snsConsumer);
                }

                services.RemoveAll<IAuditService>();
                services.AddSingleton(_auditServiceMock.Object);
                services.RemoveAll<IAmazonDynamoDB>();
                services.AddSingleton(Mock.Of<IAmazonDynamoDB>());
                services.RemoveAll<IAmazonS3>();
                services.AddSingleton(Mock.Of<IAmazonS3>());
                services.RemoveAll<IAmazonSQS>();
                services.AddSingleton(Mock.Of<IAmazonSQS>());
                services.RemoveAll<IAmazonSimpleNotificationService>();
                services.AddSingleton(Mock.Of<IAmazonSimpleNotificationService>());
            });
        });

        _client = _factory.CreateClient();
    }

    public void Dispose()
    {
        _client.Dispose();
        _factory.Dispose();
    }

    private static string SignToken(
        string userId,
        string[] roles,
        string type = "access",
        string? secret = null,
        DateTime? expires = null)
    {
        var claims = new Dictionary<string, object>
        {
            ["sub"] = userId,
            ["roles"] = roles,
            ["type"] = type,
        };
        return new JsonWebTokenHandler().CreateToken(new SecurityTokenDescriptor
        {
            Claims = claims,
            Expires = expires ?? DateTime.UtcNow.AddMinutes(5),
            SigningCredentials = new SigningCredentials(
                new SymmetricSecurityKey(Encoding.UTF8.GetBytes(secret ?? Secret)),
                SecurityAlgorithms.HmacSha256),
        });
    }

    private HttpRequestMessage Authorized(HttpMethod method, string url, string token, object? body = null)
    {
        var req = new HttpRequestMessage(method, url);
        req.Headers.Authorization = new AuthenticationHeaderValue("Bearer", token);
        if (body is not null)
        {
            req.Content = JsonContent.Create(body);
        }
        return req;
    }

    [Theory]
    [InlineData("GET", "/api/v1/audit/events")]
    [InlineData("GET", "/api/v1/audit/events/evt-1")]
    [InlineData("GET", "/api/v1/audit/reports/user/user-a")]
    [InlineData("GET", "/api/v1/audit/resources/doc-1/history")]
    [InlineData("GET", "/api/v1/audit/reports/compliance")]
    [InlineData("GET", "/api/v1/audit/export")]
    [InlineData("POST", "/api/v1/audit/archive")]
    [InlineData("GET", "/api/v1/audit/archive/doc-1")]
    [InlineData("GET", "/api/v1/audit/archive/doc-1/events")]
    [InlineData("GET", "/api/audit/archive/doc-1/events")]
    public async Task UnauthenticatedRequests_Return401(string method, string path)
    {
        using var req = new HttpRequestMessage(new HttpMethod(method), path);
        using var res = await _client.SendAsync(req);
        Assert.Equal(HttpStatusCode.Unauthorized, res.StatusCode);
    }

    [Fact]
    public async Task UnauthenticatedPostEvent_Returns401_WithoutTouchingStorage()
    {
        using var res = await _client.PostAsJsonAsync("/api/v1/audit/events", new
        {
            userId = "user-a",
            action = "create",
            resourceType = "document",
            resourceId = "doc-1",
        });

        Assert.Equal(HttpStatusCode.Unauthorized, res.StatusCode);
        _auditServiceMock.Verify(s => s.RecordEventAsync(It.IsAny<AuditEventRequest>()), Times.Never);
    }

    [Fact]
    public async Task ForgedExpiredAndRefreshTokens_Return401()
    {
        var forged = SignToken("user-a", new[] { "ADMIN" }, secret: OtherSecret);
        var expired = SignToken("user-a", new[] { "ADMIN" }, expires: DateTime.UtcNow.AddHours(-1));
        var refresh = SignToken("user-a", new[] { "ADMIN" }, type: "refresh");

        foreach (var token in new[] { forged, expired, refresh })
        {
            using var req = Authorized(HttpMethod.Get, "/api/v1/audit/events", token);
            using var res = await _client.SendAsync(req);
            Assert.Equal(HttpStatusCode.Unauthorized, res.StatusCode);
        }
    }

    [Fact]
    public async Task ArchiveHealth_RemainsAccessibleWithoutAuth()
    {
        using var res = await _client.GetAsync("/health/archive");
        Assert.Equal(HttpStatusCode.OK, res.StatusCode);
    }

    [Fact]
    public async Task RecordEvent_BindsBlankUserIdToCaller_AndRejectsCrossUserForgeryWithoutWriting()
    {
        var userAToken = SignToken("user-a", new[] { "USER" });
        var userBToken = SignToken("user-b", new[] { "USER" });

        _auditServiceMock
            .Setup(s => s.RecordEventAsync(It.Is<AuditEventRequest>(r => r.UserId == "user-a" && r.ResourceId == "doc-1")))
            .ReturnsAsync(new AuditEventResponse
            {
                Id = "evt-a",
                UserId = "user-a",
                Action = "create",
                ResourceType = "document",
                ResourceId = "doc-1",
            });

        // Blank userId is attributed to the authenticated caller.
        using (var req = Authorized(HttpMethod.Post, "/api/v1/audit/events", userAToken, new
        {
            userId = "",
            action = "create",
            resourceType = "document",
            resourceId = "doc-1",
        }))
        using (var res = await _client.SendAsync(req))
        {
            Assert.Equal(HttpStatusCode.Created, res.StatusCode);
            var body = await res.Content.ReadFromJsonAsync<AuditEventResponse>();
            Assert.Equal("user-a", body!.UserId);
        }

        // Another USER attempting to forge an event for user-a gets 403 and storage is untouched.
        using (var req = Authorized(HttpMethod.Post, "/api/v1/audit/events", userBToken, new
        {
            userId = "user-a",
            action = "delete",
            resourceType = "document",
            resourceId = "doc-1",
        }))
        using (var res = await _client.SendAsync(req))
        {
            Assert.Equal(HttpStatusCode.Forbidden, res.StatusCode);
        }

        _auditServiceMock.Verify(
            s => s.RecordEventAsync(It.Is<AuditEventRequest>(r => r.Action == "delete")),
            Times.Never);
    }

    [Fact]
    public async Task AdminProducer_CanRecordEventForAnotherUser()
    {
        var adminToken = SignToken("admin-1", new[] { "USER", "ADMIN" });

        _auditServiceMock
            .Setup(s => s.RecordEventAsync(It.Is<AuditEventRequest>(r => r.UserId == "user-a")))
            .ReturnsAsync(new AuditEventResponse
            {
                Id = "evt-admin",
                UserId = "user-a",
                Action = "share",
                ResourceType = "document",
                ResourceId = "doc-1",
            });

        using var req = Authorized(HttpMethod.Post, "/api/v1/audit/events", adminToken, new
        {
            userId = "user-a",
            action = "share",
            resourceType = "document",
            resourceId = "doc-1",
        });
        using var res = await _client.SendAsync(req);

        Assert.Equal(HttpStatusCode.Created, res.StatusCode);
        _auditServiceMock.Verify(
            s => s.RecordEventAsync(It.Is<AuditEventRequest>(r => r.UserId == "user-a")),
            Times.Once);
    }

    [Fact]
    public async Task QueryEvents_ScopesNonAdminToCaller_AndAllowsAdminOrgWide()
    {
        var userAToken = SignToken("user-a", new[] { "USER" });
        var userBToken = SignToken("user-b", new[] { "USER" });
        var adminToken = SignToken("admin-1", new[] { "ADMIN" });

        _auditServiceMock
            .Setup(s => s.QueryEventsAsync("user-a", null, null, null, null, null, 1, 20))
            .ReturnsAsync(new AuditEventPage { Events = new(), Total = 0, Page = 1, PageSize = 20 });

        _auditServiceMock
            .Setup(s => s.QueryEventsAsync(null, null, null, null, null, null, 1, 20))
            .ReturnsAsync(new AuditEventPage { Events = new(), Total = 0, Page = 1, PageSize = 20 });

        // Non-admin omitting user_id is forced to caller's own sub.
        using (var req = Authorized(HttpMethod.Get, "/api/v1/audit/events", userAToken))
        using (var res = await _client.SendAsync(req))
        {
            Assert.Equal(HttpStatusCode.OK, res.StatusCode);
        }

        // Non-admin naming another user gets 403 and repository is not queried.
        using (var req = Authorized(HttpMethod.Get, "/api/v1/audit/events?user_id=user-a", userBToken))
        using (var res = await _client.SendAsync(req))
        {
            Assert.Equal(HttpStatusCode.Forbidden, res.StatusCode);
        }

        // Admin omitting user_id queries org-wide (null userId).
        using (var req = Authorized(HttpMethod.Get, "/api/v1/audit/events", adminToken))
        using (var res = await _client.SendAsync(req))
        {
            Assert.Equal(HttpStatusCode.OK, res.StatusCode);
        }

        _auditServiceMock.Verify(s => s.QueryEventsAsync("user-a", null, null, null, null, null, 1, 20), Times.Once);
        _auditServiceMock.Verify(s => s.QueryEventsAsync(null, null, null, null, null, null, 1, 20), Times.Once);
    }

    [Fact]
    public async Task GetEvent_HidesOtherUsersEventAs404_AllowsOwnerAndAdmin()
    {
        var userAToken = SignToken("user-a", new[] { "USER" });
        var userBToken = SignToken("user-b", new[] { "USER" });
        var adminToken = SignToken("admin-1", new[] { "ADMIN" });

        _auditServiceMock
            .Setup(s => s.GetEventAsync("evt-a"))
            .ReturnsAsync(new AuditEventResponse { Id = "evt-a", UserId = "user-a", Action = "read" });

        using (var req = Authorized(HttpMethod.Get, "/api/v1/audit/events/evt-a", userAToken))
        using (var res = await _client.SendAsync(req))
        {
            Assert.Equal(HttpStatusCode.OK, res.StatusCode);
        }

        using (var req = Authorized(HttpMethod.Get, "/api/v1/audit/events/evt-a", userBToken))
        using (var res = await _client.SendAsync(req))
        {
            Assert.Equal(HttpStatusCode.NotFound, res.StatusCode);
        }

        using (var req = Authorized(HttpMethod.Get, "/api/v1/audit/events/evt-a", adminToken))
        using (var res = await _client.SendAsync(req))
        {
            Assert.Equal(HttpStatusCode.OK, res.StatusCode);
        }
    }

    [Fact]
    public async Task ResourceHistory_FiltersNonAdminToOwnEvents_AdminSeesAll()
    {
        var userAToken = SignToken("user-a", new[] { "USER" });
        var adminToken = SignToken("admin-1", new[] { "ADMIN" });

        _auditServiceMock
            .Setup(s => s.GetResourceHistoryAsync("doc-1"))
            .ReturnsAsync(() => new ResourceHistory
            {
                ResourceId = "doc-1",
                TotalEvents = 2,
                Events = new List<AuditEventResponse>
                {
                    new() { Id = "e1", UserId = "user-a", Action = "create", ResourceId = "doc-1" },
                    new() { Id = "e2", UserId = "user-b", Action = "read", ResourceId = "doc-1" },
                },
            });

        using (var req = Authorized(HttpMethod.Get, "/api/v1/audit/resources/doc-1/history", userAToken))
        using (var res = await _client.SendAsync(req))
        {
            Assert.Equal(HttpStatusCode.OK, res.StatusCode);
            var history = await res.Content.ReadFromJsonAsync<ResourceHistory>();
            Assert.Equal(1, history!.TotalEvents);
            Assert.Single(history.Events);
            Assert.Equal("user-a", history.Events[0].UserId);
        }

        using (var req = Authorized(HttpMethod.Get, "/api/v1/audit/resources/doc-1/history", adminToken))
        using (var res = await _client.SendAsync(req))
        {
            Assert.Equal(HttpStatusCode.OK, res.StatusCode);
            var history = await res.Content.ReadFromJsonAsync<ResourceHistory>();
            Assert.Equal(2, history!.TotalEvents);
            Assert.Equal(2, history.Events.Count);
        }
    }

    [Fact]
    public async Task UserReport_EnforcesOwnerOrAdmin()
    {
        var userAToken = SignToken("user-a", new[] { "USER" });
        var userBToken = SignToken("user-b", new[] { "USER" });
        var adminToken = SignToken("admin-1", new[] { "ADMIN" });

        _auditServiceMock
            .Setup(s => s.GetUserActivityReportAsync("user-a", "30d"))
            .ReturnsAsync(new UserActivityReport { UserId = "user-a", Period = "30d", TotalEvents = 1 });

        using (var req = Authorized(HttpMethod.Get, "/api/v1/audit/reports/user/user-a", userBToken))
        using (var res = await _client.SendAsync(req))
        {
            Assert.Equal(HttpStatusCode.Forbidden, res.StatusCode);
        }

        _auditServiceMock.Verify(s => s.GetUserActivityReportAsync("user-a", It.IsAny<string>()), Times.Never);

        using (var req = Authorized(HttpMethod.Get, "/api/v1/audit/reports/user/user-a", userAToken))
        using (var res = await _client.SendAsync(req))
        {
            Assert.Equal(HttpStatusCode.OK, res.StatusCode);
        }

        using (var req = Authorized(HttpMethod.Get, "/api/v1/audit/reports/user/user-a", adminToken))
        using (var res = await _client.SendAsync(req))
        {
            Assert.Equal(HttpStatusCode.OK, res.StatusCode);
        }
    }

    [Fact]
    public async Task ComplianceExportArchiveAndArchiveReads_DenyNonAdminWithoutSideEffects_AllowAdmin()
    {
        var userToken = SignToken("user-a", new[] { "USER" });
        var adminToken = SignToken("admin-1", new[] { "ADMIN" });

        // Non-admin gets 403 on every operator/admin endpoint, leaving storage untouched.
        foreach (var (method, path) in new[]
        {
            (HttpMethod.Get, "/api/v1/audit/reports/compliance"),
            (HttpMethod.Get, "/api/v1/audit/export?format=json"),
            (HttpMethod.Post, "/api/v1/audit/archive"),
            (HttpMethod.Get, "/api/v1/audit/archive/doc-1"),
            (HttpMethod.Get, "/api/v1/audit/archive/doc-1/events"),
            (HttpMethod.Get, "/api/audit/archive/doc-1/events"),
        })
        {
            using var req = Authorized(method, path, userToken);
            using var res = await _client.SendAsync(req);
            Assert.Equal(HttpStatusCode.Forbidden, res.StatusCode);
        }

        _auditServiceMock.Verify(s => s.GetComplianceReportAsync(It.IsAny<string>()), Times.Never);
        _auditServiceMock.Verify(s => s.ExportAsync(It.IsAny<DateTime>(), It.IsAny<DateTime>(), It.IsAny<string>()), Times.Never);
        _auditServiceMock.Verify(s => s.ArchiveOldEventsAsync(), Times.Never);

        // Admin succeeds on compliance, export, archive, and reaches archive-read handlers.
        _auditServiceMock
            .Setup(s => s.GetComplianceReportAsync("30d"))
            .ReturnsAsync(new ComplianceReport { Period = "30d", TotalEvents = 5 });
        _auditServiceMock
            .Setup(s => s.ExportAsync(It.IsAny<DateTime>(), It.IsAny<DateTime>(), "json"))
            .ReturnsAsync(new ExportResult { Format = "json", EventCount = 5, DownloadUrl = "s3://bucket/export.json" });
        _auditServiceMock
            .Setup(s => s.ArchiveOldEventsAsync())
            .ReturnsAsync(new ArchiveResult { ArchivedCount = 2, S3Location = "s3://bucket/archive.json" });

        using (var req = Authorized(HttpMethod.Get, "/api/v1/audit/reports/compliance", adminToken))
        using (var res = await _client.SendAsync(req))
        {
            Assert.Equal(HttpStatusCode.OK, res.StatusCode);
        }

        using (var req = Authorized(HttpMethod.Get, "/api/v1/audit/export?format=json", adminToken))
        using (var res = await _client.SendAsync(req))
        {
            Assert.Equal(HttpStatusCode.OK, res.StatusCode);
        }

        using (var req = Authorized(HttpMethod.Get, "/api/v1/audit/export?format=xml", adminToken))
        using (var res = await _client.SendAsync(req))
        {
            Assert.Equal(HttpStatusCode.BadRequest, res.StatusCode);
        }

        using (var req = Authorized(HttpMethod.Post, "/api/v1/audit/archive", adminToken))
        using (var res = await _client.SendAsync(req))
        {
            Assert.Equal(HttpStatusCode.OK, res.StatusCode);
        }

        // Archive store feature is off by default; reaching 404 (not 401/403) proves admin passed authorization.
        using (var req = Authorized(HttpMethod.Get, "/api/v1/audit/archive/doc-1", adminToken))
        using (var res = await _client.SendAsync(req))
        {
            Assert.Equal(HttpStatusCode.NotFound, res.StatusCode);
        }

        _auditServiceMock.Verify(s => s.GetComplianceReportAsync("30d"), Times.Once);
        _auditServiceMock.Verify(s => s.ExportAsync(It.IsAny<DateTime>(), It.IsAny<DateTime>(), "json"), Times.Once);
        _auditServiceMock.Verify(s => s.ArchiveOldEventsAsync(), Times.Once);
    }
}

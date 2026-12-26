using System.Diagnostics;
using System.Text.Json;
using System.Text.Json.Nodes;
using Microsoft.AspNetCore.Mvc;
using N2Sql.Api.Data;
using N2Sql.Api.Models;
using N2Sql.Api.Services;

namespace N2Sql.Api.Controllers;

[ApiController]
[Route("api")]
public class ChatController : ControllerBase
{
    private readonly PythonAiClient _pythonClient;
    private readonly HistoryDbContext _db;
    private readonly ILogger<ChatController> _logger;

    public ChatController(
        PythonAiClient pythonClient,
        HistoryDbContext db,
        ILogger<ChatController> logger)
    {
        _pythonClient = pythonClient;
        _db = db;
        _logger = logger;
    }

    [HttpGet("status")]
    public async Task<IActionResult> GetStatus(CancellationToken ct)
    {
        var result = await _pythonClient.GetStatusAsync(ct);
        return ToJsonResult(result.StatusCode, result.JsonBody);
    }

    [HttpPost("chat")]
    public async Task<IActionResult> Chat([FromBody] ChatRequest request, CancellationToken ct)
    {
        var trimmed = request.Question?.Trim() ?? string.Empty;
        if (trimmed.Length == 0 || trimmed.Length > 2000)
        {
            return BadRequest(new ErrorResponse("Question must be between 1 and 2,000 characters."));
        }

        var stopwatch = Stopwatch.StartNew();
        var result = await _pythonClient.QueryAsync(request, ct);
        stopwatch.Stop();

        var succeeded = result.StatusCode is >= 200 and < 300;
        var (route, generatedSql) = succeeded
            ? ExtractSafeMetadata(result.JsonBody)
            : ("unknown", null);

        int? historyId = await TrySaveHistoryAsync(
            trimmed,
            route,
            generatedSql,
            succeeded,
            stopwatch.ElapsedMilliseconds);

        var bodyWithHistoryId = AttachHistoryId(result.JsonBody, historyId);
        return ToJsonResult(result.StatusCode, bodyWithHistoryId);
    }

    private async Task<int?> TrySaveHistoryAsync(
        string question,
        string route,
        string? generatedSql,
        bool succeeded,
        long responseTimeMs)
    {
        try
        {
            var entry = new QueryHistoryEntry
            {
                CreatedAtUtc = DateTime.UtcNow,
                Question = question,
                Route = route,
                GeneratedSql = generatedSql,
                Succeeded = succeeded,
                ResponseTimeMs = responseTimeMs
            };

            _db.QueryHistory.Add(entry);
            await _db.SaveChangesAsync(CancellationToken.None);
            return entry.Id;
        }
        catch (Exception ex)
        {
            // A failed history write must never break the chat answer
            _logger.LogWarning(ex, "Could not save chat history entry.");
            return null;
        }
    }

    private static (string Route, string? GeneratedSql) ExtractSafeMetadata(string jsonBody)
    {
        try
        {
            using var doc = JsonDocument.Parse(jsonBody);
            if (doc.RootElement.ValueKind != JsonValueKind.Object)
            {
                return ("unknown", null);
            }

            var route = "unknown";
            if (doc.RootElement.TryGetProperty("route", out var routeEl) &&
                routeEl.ValueKind == JsonValueKind.String)
            {
                var value = routeEl.GetString()?.Trim();
                if (!string.IsNullOrEmpty(value))
                {
                    route = value.Length <= 32 ? value : value[..32];
                }
            }

            string? generatedSql = null;
            if (doc.RootElement.TryGetProperty("sql", out var sqlEl) &&
                sqlEl.ValueKind == JsonValueKind.String)
            {
                var sql = sqlEl.GetString()?.Trim();
                if (!string.IsNullOrEmpty(sql))
                {
                    generatedSql = sql;
                }
            }

            return (route, generatedSql);
        }
        catch (JsonException)
        {
            return ("unknown", null);
        }
    }

    private static string AttachHistoryId(string jsonBody, int? historyId)
    {
        try
        {
            if (JsonNode.Parse(jsonBody) is JsonObject obj)
            {
                obj["historyId"] = historyId;
                return obj.ToJsonString();
            }
        }
        catch (JsonException)
        {
            // Keep original body if response is not a JSON object
        }

        return jsonBody;
    }

    private static ContentResult ToJsonResult(int statusCode, string jsonBody) =>
        new()
        {
            StatusCode = statusCode,
            Content = jsonBody,
            ContentType = "application/json"
        };
}

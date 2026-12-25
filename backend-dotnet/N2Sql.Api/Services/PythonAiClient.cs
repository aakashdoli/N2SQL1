using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text.Json;
using N2Sql.Api.Models;

namespace N2Sql.Api.Services;

public class PythonAiClient
{
    private readonly HttpClient _http;
    private readonly ILogger<PythonAiClient> _logger;

    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.CamelCase
    };

    public PythonAiClient(HttpClient http, ILogger<PythonAiClient> logger)
    {
        _http = http;
        _logger = logger;
    }

    public Task<PythonProxyResult> GetStatusAsync(CancellationToken ct = default)
    {
        return SendAsync(() => _http.GetAsync("/health", ct), ct);
    }

    public Task<PythonProxyResult> QueryAsync(ChatRequest request, CancellationToken ct = default)
    {
        var payload = new PythonQueryPayload(
            Question: request.Question.Trim(),
            Mode: string.IsNullOrWhiteSpace(request.Mode) ? "auto" : request.Mode.Trim(),
            Provider: string.IsNullOrWhiteSpace(request.Provider) ? "gemini" : request.Provider.Trim(),
            Model: string.IsNullOrWhiteSpace(request.Model) ? null : request.Model.Trim()
        );

        return SendAsync(() => _http.PostAsJsonAsync("/api/query", payload, ct), ct);
    }

    public async Task<PythonProxyResult> UploadDocumentAsync(
        IFormFile file,
        bool replace,
        CancellationToken ct = default)
    {
        using var form = new MultipartFormDataContent();
        await using var stream = file.OpenReadStream();
        using var fileContent = new StreamContent(stream);
        fileContent.Headers.ContentType = new MediaTypeHeaderValue("application/pdf");

        form.Add(fileContent, "file", Path.GetFileName(file.FileName));
        form.Add(new StringContent(replace ? "true" : "false"), "replace");

        return await SendAsync(() => _http.PostAsync("/api/documents/upload", form, ct), ct);
    }

    public Task<PythonProxyResult> DeleteDocumentAsync(string sourceName, CancellationToken ct = default)
    {
        var encoded = Uri.EscapeDataString(sourceName);
        return SendAsync(() => _http.DeleteAsync($"/api/documents/{encoded}", ct), ct);
    }

    public async Task<PythonProxyResult> UploadDatabaseAsync(
        IFormFile file,
        string? tableName,
        CancellationToken ct = default)
    {
        using var form = new MultipartFormDataContent();
        await using var stream = file.OpenReadStream();
        using var fileContent = new StreamContent(stream);
        fileContent.Headers.ContentType = new MediaTypeHeaderValue("application/octet-stream");

        form.Add(fileContent, "file", Path.GetFileName(file.FileName));
        if (!string.IsNullOrWhiteSpace(tableName))
        {
            form.Add(new StringContent(tableName.Trim()), "table_name");
        }

        return await SendAsync(() => _http.PostAsync("/api/database/upload", form, ct), ct);
    }

    public Task<PythonProxyResult> DeleteDatabaseAsync(CancellationToken ct = default)
    {
        return SendAsync(() => _http.DeleteAsync("/api/database", ct), ct);
    }

    private async Task<PythonProxyResult> SendAsync(
        Func<Task<HttpResponseMessage>> call,
        CancellationToken ct)
    {
        try
        {
            using var response = await call();
            var body = await response.Content.ReadAsStringAsync(ct);

            if (response.IsSuccessStatusCode)
            {
                return new PythonProxyResult((int)response.StatusCode, string.IsNullOrWhiteSpace(body) ? "{}" : body);
            }

            var message = ExtractErrorMessage(body)
                ?? $"The AI service returned an error ({(int)response.StatusCode}).";

            var statusCode = (int)response.StatusCode >= 500
                ? (int)HttpStatusCode.BadGateway
                : (int)response.StatusCode;

            return ErrorResult(statusCode, message);
        }
        catch (OperationCanceledException) when (!ct.IsCancellationRequested)
        {
            _logger.LogWarning("Request to Python AI API timed out.");
            return ErrorResult(
                (int)HttpStatusCode.GatewayTimeout,
                "The AI service timed out. Please try again."
            );
        }
        catch (HttpRequestException ex)
        {
            _logger.LogWarning(ex, "Could not reach Python AI API.");
            return ErrorResult(
                (int)HttpStatusCode.BadGateway,
                "The AI service is currently unavailable. Please make sure the Python API is running."
            );
        }
    }

    private static PythonProxyResult ErrorResult(int statusCode, string message)
    {
        var json = JsonSerializer.Serialize(new ErrorResponse(message), JsonOptions);
        return new PythonProxyResult(statusCode, json);
    }

    private static string? ExtractErrorMessage(string body)
    {
        if (string.IsNullOrWhiteSpace(body))
        {
            return null;
        }

        try
        {
            using var doc = JsonDocument.Parse(body);
            if (doc.RootElement.ValueKind != JsonValueKind.Object)
            {
                return null;
            }
            if (doc.RootElement.TryGetProperty("detail", out var detail) && detail.ValueKind == JsonValueKind.String)
            {
                return detail.GetString();
            }
            if (doc.RootElement.TryGetProperty("error", out var error) && error.ValueKind == JsonValueKind.String)
            {
                return error.GetString();
            }
        }
        catch (JsonException)
        {
            // Ignore non-JSON error bodies from upstream so we never leak raw server output
        }

        return null;
    }
}

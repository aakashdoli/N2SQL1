using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text;
using System.Text.Json;

namespace N2Sql.Api.Tests;

public class ApiTests
{
    private static HttpResponseMessage JsonResponse(HttpStatusCode status, string json) =>
        new(status)
        {
            Content = new StringContent(json, Encoding.UTF8, "application/json")
        };

    [Fact]
    public async Task Healthz_ReturnsOk_WithoutCallingPython()
    {
        var handler = new FakePythonHandler((_, _) =>
            throw new InvalidOperationException("/healthz should not call the Python API."));

        using var factory = new TestApiFactory(handler);
        using var client = factory.CreateClient();

        var response = await client.GetAsync("/healthz");

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        var body = await response.Content.ReadAsStringAsync();
        Assert.Contains("\"status\":\"ok\"", body);
        Assert.Empty(handler.ReceivedRequests);
    }

    [Fact]
    public async Task GetStatus_ReturnsOk_WhenPythonApiSucceeds()
    {
        var handler = new FakePythonHandler((req, _) =>
        {
            Assert.Equal(HttpMethod.Get, req.Method);
            Assert.Equal("/health", req.RequestUri?.AbsolutePath);
            return Task.FromResult(JsonResponse(
                HttpStatusCode.OK,
                """{"status":"ok","database":"demo.db","tables":["orders"],"documents":[]}"""
            ));
        });

        using var factory = new TestApiFactory(handler);
        using var client = factory.CreateClient();

        var response = await client.GetAsync("/api/status");

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        var body = await response.Content.ReadAsStringAsync();
        Assert.Contains("\"database\":\"demo.db\"", body);
    }

    [Fact]
    public async Task Chat_ReturnsOk_WhenPythonApiSucceeds()
    {
        var handler = new FakePythonHandler((req, _) =>
        {
            Assert.Equal(HttpMethod.Post, req.Method);
            Assert.Equal("/api/query", req.RequestUri?.AbsolutePath);
            return Task.FromResult(JsonResponse(
                HttpStatusCode.OK,
                """{"route":"sql","confidence":0.95,"reason":"SQL query","answer":"There are 12 stores.","sql":"SELECT COUNT(*) FROM stores;","columns":["cnt"],"rows":[{"cnt":12}],"row_count":1,"tables_used":["stores"],"citations":[]}"""
            ));
        });

        using var factory = new TestApiFactory(handler);
        using var client = factory.CreateClient();

        var response = await client.PostAsJsonAsync("/api/chat", new
        {
            question = "How many stores are there?",
            mode = "auto",
            provider = "gemini"
        });

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        var body = await response.Content.ReadAsStringAsync();
        Assert.Contains("There are 12 stores.", body);
        Assert.Single(handler.ReceivedRequests);
    }

    [Theory]
    [InlineData("")]
    [InlineData("    ")]
    public async Task Chat_ReturnsBadRequest_WhenQuestionIsEmpty(string badQuestion)
    {
        var handler = new FakePythonHandler((_, _) =>
            throw new InvalidOperationException("Python API should not be called for invalid input."));

        using var factory = new TestApiFactory(handler);
        using var client = factory.CreateClient();

        var response = await client.PostAsJsonAsync("/api/chat", new { question = badQuestion });

        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
        var body = await response.Content.ReadAsStringAsync();
        Assert.Contains("error", body, StringComparison.OrdinalIgnoreCase);
        Assert.Empty(handler.ReceivedRequests);
    }

    [Fact]
    public async Task Chat_ReturnsBadRequest_WhenQuestionExceeds2000Characters()
    {
        var handler = new FakePythonHandler((_, _) =>
            throw new InvalidOperationException("Python API should not be called for oversized input."));

        using var factory = new TestApiFactory(handler);
        using var client = factory.CreateClient();

        var tooLong = new string('a', 2001);
        var response = await client.PostAsJsonAsync("/api/chat", new { question = tooLong });

        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
        var body = await response.Content.ReadAsStringAsync();
        Assert.Contains("2,000", body);
        Assert.Empty(handler.ReceivedRequests);
    }

    [Fact]
    public async Task Chat_ReturnsGatewayTimeout_WithCleanError_WhenPythonTimesOut()
    {
        var handler = new FakePythonHandler((_, _) =>
            throw new TaskCanceledException("Simulated timeout"));

        using var factory = new TestApiFactory(handler);
        using var client = factory.CreateClient();

        var response = await client.PostAsJsonAsync("/api/chat", new { question = "Count orders" });

        Assert.Equal(HttpStatusCode.GatewayTimeout, response.StatusCode);
        var body = await response.Content.ReadAsStringAsync();
        using var doc = JsonDocument.Parse(body);
        var error = doc.RootElement.GetProperty("error").GetString();
        Assert.Contains("timed out", error, StringComparison.OrdinalIgnoreCase);
        Assert.DoesNotContain("TaskCanceledException", body);
        Assert.DoesNotContain("at N2Sql", body);
    }

    [Fact]
    public async Task Chat_ReturnsBadGateway_WithCleanError_WhenPythonIsOffline()
    {
        var handler = new FakePythonHandler((_, _) =>
            throw new HttpRequestException("Connection refused"));

        using var factory = new TestApiFactory(handler);
        using var client = factory.CreateClient();

        var response = await client.PostAsJsonAsync("/api/chat", new { question = "Count orders" });

        Assert.Equal(HttpStatusCode.BadGateway, response.StatusCode);
        var body = await response.Content.ReadAsStringAsync();
        using var doc = JsonDocument.Parse(body);
        var error = doc.RootElement.GetProperty("error").GetString();
        Assert.Contains("unavailable", error, StringComparison.OrdinalIgnoreCase);
        Assert.DoesNotContain("HttpRequestException", body);
        Assert.DoesNotContain("Connection refused", body);
    }

    [Fact]
    public async Task UploadDocument_ReturnsOk_WhenPdfIsValid()
    {
        var handler = new FakePythonHandler((req, _) =>
        {
            Assert.Equal(HttpMethod.Post, req.Method);
            Assert.Equal("/api/documents/upload", req.RequestUri?.AbsolutePath);
            return Task.FromResult(JsonResponse(
                HttpStatusCode.OK,
                """{"source":"policy.pdf","chunks_indexed":4,"replaced_previous":true}"""
            ));
        });

        using var factory = new TestApiFactory(handler);
        using var client = factory.CreateClient();

        using var form = new MultipartFormDataContent();
        var fileBytes = new ByteArrayContent("%PDF-1.4 fake content"u8.ToArray());
        fileBytes.Headers.ContentType = new MediaTypeHeaderValue("application/pdf");
        form.Add(fileBytes, "file", "policy.pdf");

        var response = await client.PostAsync("/api/documents/upload", form);

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        var body = await response.Content.ReadAsStringAsync();
        Assert.Contains("policy.pdf", body);
    }

    [Fact]
    public async Task UploadDocument_ReturnsBadRequest_WhenFileIsNotPdf()
    {
        var handler = new FakePythonHandler((_, _) =>
            throw new InvalidOperationException("Python API should not be called for wrong file type."));

        using var factory = new TestApiFactory(handler);
        using var client = factory.CreateClient();

        using var form = new MultipartFormDataContent();
        form.Add(new ByteArrayContent("hello"u8.ToArray()), "file", "notes.txt");

        var response = await client.PostAsync("/api/documents/upload", form);

        Assert.Equal(HttpStatusCode.BadRequest, response.StatusCode);
        var body = await response.Content.ReadAsStringAsync();
        Assert.Contains(".pdf", body);
        Assert.Empty(handler.ReceivedRequests);
    }

    [Fact]
    public async Task UploadDocument_ReturnsPayloadTooLarge_WhenFileExceedsLimit()
    {
        var handler = new FakePythonHandler((_, _) =>
            throw new InvalidOperationException("Python API should not be called for oversized file."));

        // Set a tiny 100-byte limit in test config
        using var factory = new TestApiFactory(handler, maxFileSizeBytes: 100);
        using var client = factory.CreateClient();

        using var form = new MultipartFormDataContent();
        form.Add(new ByteArrayContent(new byte[250]), "file", "big.pdf");

        var response = await client.PostAsync("/api/documents/upload", form);

        Assert.Equal(HttpStatusCode.RequestEntityTooLarge, response.StatusCode);
        Assert.Empty(handler.ReceivedRequests);
    }

    [Fact]
    public async Task DeleteDocument_ForwardsValidName_AndRejectsPathTraversal()
    {
        var handler = new FakePythonHandler((req, _) =>
        {
            Assert.Equal(HttpMethod.Delete, req.Method);
            Assert.Equal("/api/documents/policy.pdf", req.RequestUri?.AbsolutePath);
            return Task.FromResult(JsonResponse(
                HttpStatusCode.OK,
                """{"source":"policy.pdf","chunks_removed":4}"""
            ));
        });

        using var factory = new TestApiFactory(handler);
        using var client = factory.CreateClient();

        var okRes = await client.DeleteAsync("/api/documents/policy.pdf");
        Assert.Equal(HttpStatusCode.OK, okRes.StatusCode);

        var badRes = await client.DeleteAsync("/api/documents/..%2Fsecret.pdf");
        Assert.Equal(HttpStatusCode.BadRequest, badRes.StatusCode);
    }

    [Fact]
    public async Task UploadAndDeleteDatabase_ForwardsValidCsv_AndRejectsWrongExtension()
    {
        var handler = new FakePythonHandler((req, _) =>
        {
            if (req.Method == HttpMethod.Post)
            {
                Assert.Equal("/api/database/upload", req.RequestUri?.AbsolutePath);
                return Task.FromResult(JsonResponse(
                    HttpStatusCode.OK,
                    """{"database":"plans.csv","tables":["plans"],"rows_loaded":5}"""
                ));
            }

            Assert.Equal(HttpMethod.Delete, req.Method);
            Assert.Equal("/api/database", req.RequestUri?.AbsolutePath);
            return Task.FromResult(JsonResponse(
                HttpStatusCode.OK,
                """{"database":null,"tables":[]}"""
            ));
        });

        using var factory = new TestApiFactory(handler);
        using var client = factory.CreateClient();

        // Reject unsupported file type
        using var badForm = new MultipartFormDataContent();
        badForm.Add(new ByteArrayContent("exe"u8.ToArray()), "file", "bad.exe");
        var badRes = await client.PostAsync("/api/database/upload", badForm);
        Assert.Equal(HttpStatusCode.BadRequest, badRes.StatusCode);

        // Accept valid CSV
        using var csvForm = new MultipartFormDataContent();
        csvForm.Add(new ByteArrayContent("id,name\n1,Plan A\n"u8.ToArray()), "file", "plans.csv");
        csvForm.Add(new StringContent("plans"), "table_name");
        var okRes = await client.PostAsync("/api/database/upload", csvForm);
        Assert.Equal(HttpStatusCode.OK, okRes.StatusCode);

        // Delete database
        var delRes = await client.DeleteAsync("/api/database");
        Assert.Equal(HttpStatusCode.OK, delRes.StatusCode);
    }

    [Fact]
    public async Task Cors_AllowsAngularOrigin_AndBlocksUnknownOrigin()
    {
        var handler = new FakePythonHandler((_, _) =>
            Task.FromResult(JsonResponse(HttpStatusCode.OK, """{"status":"ok"}""")));

        using var factory = new TestApiFactory(handler);
        using var client = factory.CreateClient();

        // Allowed Angular origin
        var allowedReq = new HttpRequestMessage(HttpMethod.Get, "/api/status");
        allowedReq.Headers.Add("Origin", "http://localhost:4200");
        var allowedRes = await client.SendAsync(allowedReq);
        Assert.True(allowedRes.Headers.TryGetValues("Access-Control-Allow-Origin", out var allowedValues));
        Assert.Contains("http://localhost:4200", allowedValues);

        // Unknown origin should NOT receive CORS allow header
        var blockedReq = new HttpRequestMessage(HttpMethod.Get, "/api/status");
        blockedReq.Headers.Add("Origin", "https://evil.example.com");
        var blockedRes = await client.SendAsync(blockedReq);
        Assert.False(blockedRes.Headers.Contains("Access-Control-Allow-Origin"));
    }
}

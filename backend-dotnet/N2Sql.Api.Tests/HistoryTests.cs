using System.Net;
using System.Net.Http.Json;
using System.Text;
using System.Text.Json;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using N2Sql.Api.Data;
using N2Sql.Api.Models;
using N2Sql.Api.Options;

namespace N2Sql.Api.Tests;

public class HistoryTests
{
    private static HttpResponseMessage JsonResponse(HttpStatusCode status, string json) =>
        new(status)
        {
            Content = new StringContent(json, Encoding.UTF8, "application/json")
        };

    [Fact]
    public void PythonApiOptions_DefaultsTo60SecondTimeout()
    {
        var options = new PythonApiOptions();
        Assert.Equal(60, options.TimeoutSeconds);
    }

    [Fact]
    public async Task GetHistory_ReturnsEmptyPage_WhenNoData()
    {
        var handler = new FakePythonHandler((_, _) =>
            throw new InvalidOperationException("Python API should not be called."));

        using var factory = new TestApiFactory(handler);
        using var client = factory.CreateClient();

        var response = await client.GetAsync("/api/history");

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        var page = await response.Content.ReadFromJsonAsync<HistoryPageResponse>();
        Assert.NotNull(page);
        Assert.Empty(page.Items);
        Assert.Equal(1, page.Page);
        Assert.Equal(20, page.PageSize);
        Assert.Equal(0, page.TotalCount);
        Assert.Equal(0, page.TotalPages);
    }

    [Fact]
    public async Task Chat_SavesHistoryAndReturnsHistoryId_WithoutSavingAnswerRowsOrKeys()
    {
        var handler = new FakePythonHandler((_, _) => Task.FromResult(JsonResponse(
            HttpStatusCode.OK,
            """{"route":"sql","answer":"Secret customer row value: Customer 001","sql":"SELECT COUNT(*) FROM stores;","rows":[{"customer":"Customer 001","secret":"SECRET_ROW_VALUE"}],"row_count":1}"""
        )));

        using var factory = new TestApiFactory(handler);
        using var client = factory.CreateClient();

        var chatRes = await client.PostAsJsonAsync("/api/chat", new
        {
            question = "How many stores are there?"
        });

        Assert.Equal(HttpStatusCode.OK, chatRes.StatusCode);
        var chatBody = await chatRes.Content.ReadAsStringAsync();
        using var chatJson = JsonDocument.Parse(chatBody);
        var historyId = chatJson.RootElement.GetProperty("historyId").GetInt32();
        Assert.True(historyId > 0);

        var historyRes = await client.GetAsync("/api/history");
        Assert.Equal(HttpStatusCode.OK, historyRes.StatusCode);
        var historyBody = await historyRes.Content.ReadAsStringAsync();
        Assert.DoesNotContain("SECRET_ROW_VALUE", historyBody);
        Assert.DoesNotContain("Customer 001", historyBody);

        var page = JsonSerializer.Deserialize<HistoryPageResponse>(
            historyBody,
            new JsonSerializerOptions { PropertyNameCaseInsensitive = true });
        Assert.NotNull(page);
        var item = Assert.Single(page.Items);
        Assert.Equal(historyId, item.Id);
        Assert.Equal("How many stores are there?", item.Question);
        Assert.Equal("sql", item.Route);
        Assert.Equal("SELECT COUNT(*) FROM stores;", item.GeneratedSql);
        Assert.True(item.Succeeded);
        Assert.True(item.ResponseTimeMs >= 0);
        Assert.Null(item.Feedback);
    }

    [Fact]
    public async Task Chat_SavesFailedQuestion_WithoutSavingErrorText()
    {
        var handler = new FakePythonHandler((_, _) => Task.FromResult(JsonResponse(
            HttpStatusCode.ServiceUnavailable,
            """{"detail":"SENSITIVE_BACKEND_ERROR_DETAILS"}"""
        )));

        using var factory = new TestApiFactory(handler);
        using var client = factory.CreateClient();

        var chatRes = await client.PostAsJsonAsync("/api/chat", new
        {
            question = "Show total contributions"
        });

        Assert.Equal(HttpStatusCode.BadGateway, chatRes.StatusCode);
        var chatBody = await chatRes.Content.ReadAsStringAsync();
        using var chatJson = JsonDocument.Parse(chatBody);
        var historyId = chatJson.RootElement.GetProperty("historyId").GetInt32();
        Assert.True(historyId > 0);

        var historyBody = await client.GetStringAsync("/api/history");
        Assert.DoesNotContain("SENSITIVE_BACKEND_ERROR_DETAILS", historyBody);

        var page = JsonSerializer.Deserialize<HistoryPageResponse>(
            historyBody,
            new JsonSerializerOptions { PropertyNameCaseInsensitive = true });
        Assert.NotNull(page);
        var item = Assert.Single(page.Items);
        Assert.Equal("Show total contributions", item.Question);
        Assert.Equal("unknown", item.Route);
        Assert.Null(item.GeneratedSql);
        Assert.False(item.Succeeded);
    }

    [Fact]
    public async Task Chat_StillReturnsAnswer_WhenHistorySaveFails()
    {
        var handler = new FakePythonHandler((_, _) => Task.FromResult(JsonResponse(
            HttpStatusCode.OK,
            """{"route":"sql","answer":"There are 12 stores.","sql":"SELECT COUNT(*) FROM stores;"}"""
        )));

        using var factory = new TestApiFactory(handler);
        using var client = factory.CreateClient();

        // Break the SQLite table after startup so SaveChangesAsync throws
        using (var scope = factory.Services.CreateScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<HistoryDbContext>();
            await db.Database.ExecuteSqlRawAsync("DROP TABLE QueryHistory;");
        }

        var response = await client.PostAsJsonAsync("/api/chat", new
        {
            question = "How many stores are there?"
        });

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        var body = await response.Content.ReadAsStringAsync();
        using var doc = JsonDocument.Parse(body);
        Assert.Equal("There are 12 stores.", doc.RootElement.GetProperty("answer").GetString());
        Assert.Equal(JsonValueKind.Null, doc.RootElement.GetProperty("historyId").ValueKind);
    }

    [Fact]
    public async Task GetHistory_ReturnsNewestFirst_AndCapsPageSizeAt50()
    {
        var handler = new FakePythonHandler((_, _) =>
            throw new InvalidOperationException("Python API should not be called."));

        using var factory = new TestApiFactory(handler);
        using var client = factory.CreateClient();

        var baseTime = new DateTime(2026, 12, 1, 10, 0, 0, DateTimeKind.Utc);
        using (var scope = factory.Services.CreateScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<HistoryDbContext>();
            for (var i = 1; i <= 55; i++)
            {
                db.QueryHistory.Add(new QueryHistoryEntry
                {
                    CreatedAtUtc = baseTime.AddMinutes(i),
                    Question = $"Question {i:D2}",
                    Route = "sql",
                    GeneratedSql = "SELECT 1;",
                    Succeeded = true,
                    ResponseTimeMs = 100 + i
                });
            }
            await db.SaveChangesAsync();
        }

        // Requesting pageSize=100 should cap at 50
        var page1 = await client.GetFromJsonAsync<HistoryPageResponse>("/api/history?page=1&pageSize=100");
        Assert.NotNull(page1);
        Assert.Equal(1, page1.Page);
        Assert.Equal(50, page1.PageSize);
        Assert.Equal(55, page1.TotalCount);
        Assert.Equal(2, page1.TotalPages);
        Assert.Equal(50, page1.Items.Count);
        Assert.Equal("Question 55", page1.Items[0].Question);
        Assert.Equal("Question 06", page1.Items[^1].Question);

        var page2 = await client.GetFromJsonAsync<HistoryPageResponse>("/api/history?page=2&pageSize=50");
        Assert.NotNull(page2);
        Assert.Equal(5, page2.Items.Count);
        Assert.Equal("Question 05", page2.Items[0].Question);
        Assert.Equal("Question 01", page2.Items[^1].Question);
    }

    [Fact]
    public async Task SubmitFeedback_SavesWrongWithReason_AndCanSwitchToCorrect()
    {
        var handler = new FakePythonHandler((_, _) => Task.FromResult(JsonResponse(
            HttpStatusCode.OK,
            """{"route":"sql","answer":"42","sql":"SELECT 42;"}"""
        )));

        using var factory = new TestApiFactory(handler);
        using var client = factory.CreateClient();

        var chatRes = await client.PostAsJsonAsync("/api/chat", new { question = "What is the answer?" });
        using var chatDoc = JsonDocument.Parse(await chatRes.Content.ReadAsStringAsync());
        var id = chatDoc.RootElement.GetProperty("historyId").GetInt32();

        // Mark wrong with an allowed reason
        var wrongRes = await client.PostAsJsonAsync($"/api/history/{id}/feedback", new
        {
            rating = "wrong",
            reason = "wrong_sql"
        });
        Assert.Equal(HttpStatusCode.OK, wrongRes.StatusCode);
        var wrongItem = await wrongRes.Content.ReadFromJsonAsync<HistoryItemDto>();
        Assert.NotNull(wrongItem);
        Assert.Equal("wrong", wrongItem.Feedback);
        Assert.Equal("wrong_sql", wrongItem.FeedbackReason);
        Assert.NotNull(wrongItem.FeedbackAtUtc);

        // Update to correct — clears previous reason
        var correctRes = await client.PostAsJsonAsync($"/api/history/{id}/feedback", new
        {
            rating = "correct"
        });
        Assert.Equal(HttpStatusCode.OK, correctRes.StatusCode);
        var correctItem = await correctRes.Content.ReadFromJsonAsync<HistoryItemDto>();
        Assert.NotNull(correctItem);
        Assert.Equal("correct", correctItem.Feedback);
        Assert.Null(correctItem.FeedbackReason);
    }

    [Fact]
    public async Task SubmitFeedback_ValidatesRatingReasonAndUnknownId()
    {
        var handler = new FakePythonHandler((_, _) => Task.FromResult(JsonResponse(
            HttpStatusCode.OK,
            """{"route":"document","answer":"Policy summary"}"""
        )));

        using var factory = new TestApiFactory(handler);
        using var client = factory.CreateClient();

        // Unknown ID -> 404
        var notFoundRes = await client.PostAsJsonAsync("/api/history/99999/feedback", new
        {
            rating = "correct"
        });
        Assert.Equal(HttpStatusCode.NotFound, notFoundRes.StatusCode);

        // Create a real entry for 400 validation checks
        var chatRes = await client.PostAsJsonAsync("/api/chat", new { question = "What does the policy say?" });
        using var chatDoc = JsonDocument.Parse(await chatRes.Content.ReadAsStringAsync());
        var id = chatDoc.RootElement.GetProperty("historyId").GetInt32();

        var badRating = await client.PostAsJsonAsync($"/api/history/{id}/feedback", new { rating = "maybe" });
        Assert.Equal(HttpStatusCode.BadRequest, badRating.StatusCode);

        var badReason = await client.PostAsJsonAsync($"/api/history/{id}/feedback", new
        {
            rating = "wrong",
            reason = "not_in_list"
        });
        Assert.Equal(HttpStatusCode.BadRequest, badReason.StatusCode);

        var reasonOnCorrect = await client.PostAsJsonAsync($"/api/history/{id}/feedback", new
        {
            rating = "correct",
            reason = "wrong_sql"
        });
        Assert.Equal(HttpStatusCode.BadRequest, reasonOnCorrect.StatusCode);
    }

    [Fact]
    public async Task SubmitFeedback_ReturnsConflict_WhenQuestionFailed()
    {
        var handler = new FakePythonHandler((_, _) => Task.FromResult(JsonResponse(
            HttpStatusCode.ServiceUnavailable,
            """{"detail":"Backend unavailable"}"""
        )));

        using var factory = new TestApiFactory(handler);
        using var client = factory.CreateClient();

        var chatRes = await client.PostAsJsonAsync("/api/chat", new { question = "Count stores" });
        using var chatDoc = JsonDocument.Parse(await chatRes.Content.ReadAsStringAsync());
        var id = chatDoc.RootElement.GetProperty("historyId").GetInt32();

        var feedbackRes = await client.PostAsJsonAsync($"/api/history/{id}/feedback", new
        {
            rating = "correct"
        });

        Assert.Equal(HttpStatusCode.Conflict, feedbackRes.StatusCode);
        var body = await feedbackRes.Content.ReadAsStringAsync();
        Assert.Contains("successful", body, StringComparison.OrdinalIgnoreCase);
    }

    [Fact]
    public async Task GetHistory_ReturnsUtcDatesEndingInZ_WhenReadFromSqlite()
    {
        var handler = new FakePythonHandler((_, _) => Task.FromResult(JsonResponse(
            HttpStatusCode.OK,
            """{"route":"sql","answer":"12","sql":"SELECT 12;"}"""
        )));

        using var factory = new TestApiFactory(handler);
        using var client = factory.CreateClient();

        var chatRes = await client.PostAsJsonAsync("/api/chat", new { question = "How many stores?" });
        using var chatDoc = JsonDocument.Parse(await chatRes.Content.ReadAsStringAsync());
        var id = chatDoc.RootElement.GetProperty("historyId").GetInt32();

        var fbRes = await client.PostAsJsonAsync($"/api/history/{id}/feedback", new { rating = "correct" });
        Assert.Equal(HttpStatusCode.OK, fbRes.StatusCode);

        var historyJson = await client.GetStringAsync("/api/history?page=1&pageSize=10");
        using var doc = JsonDocument.Parse(historyJson);
        var item = doc.RootElement.GetProperty("items")[0];

        var createdAt = item.GetProperty("createdAtUtc").GetString();
        var feedbackAt = item.GetProperty("feedbackAtUtc").GetString();

        Assert.NotNull(createdAt);
        Assert.EndsWith("Z", createdAt);
        Assert.NotNull(feedbackAt);
        Assert.EndsWith("Z", feedbackAt);
    }

    [Fact]
    public async Task GetHistory_ReturnsEmptyPage_WhenPageNumberIsVeryLarge()
    {
        var handler = new FakePythonHandler((_, _) =>
            throw new InvalidOperationException("Python API should not be called."));

        using var factory = new TestApiFactory(handler);
        using var client = factory.CreateClient();

        using (var scope = factory.Services.CreateScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<HistoryDbContext>();
            db.QueryHistory.AddRange(
                new QueryHistoryEntry { Question = "Q1", Route = "sql", Succeeded = true, ResponseTimeMs = 100 },
                new QueryHistoryEntry { Question = "Q2", Route = "sql", Succeeded = true, ResponseTimeMs = 200 }
            );
            await db.SaveChangesAsync();
        }

        var response = await client.GetAsync($"/api/history?page={int.MaxValue}&pageSize=50");

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        var page = await response.Content.ReadFromJsonAsync<HistoryPageResponse>();
        Assert.NotNull(page);
        Assert.Empty(page.Items);
        Assert.Equal(int.MaxValue, page.Page);
        Assert.Equal(50, page.PageSize);
        Assert.Equal(2, page.TotalCount);
        Assert.Equal(1, page.TotalPages);
    }

    [Fact]
    public async Task GetSummary_ReturnsZeroAndNotMeasuredYet_WhenNoData()
    {
        var handler = new FakePythonHandler((_, _) =>
            throw new InvalidOperationException("Python API should not be called."));

        using var factory = new TestApiFactory(handler);
        using var client = factory.CreateClient();

        var response = await client.GetAsync("/api/history/summary");

        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        var summary = await response.Content.ReadFromJsonAsync<HistorySummaryResponse>();
        Assert.NotNull(summary);
        Assert.Equal(0, summary.TotalQuestions);
        Assert.Equal(0, summary.SuccessfulQuestions);
        Assert.Equal(0, summary.FailedQuestions);
        Assert.Equal(0, summary.FeedbackCount);
        Assert.Null(summary.PercentCorrect);
        Assert.Equal("not measured yet", summary.PercentCorrectDisplay);
        Assert.Null(summary.MedianResponseTimeMs);
    }

    [Fact]
    public async Task GetSummary_ReturnsNotMeasuredYet_AndOddMedian_WhenQuestionsHaveNoFeedback()
    {
        var handler = new FakePythonHandler((_, _) =>
            throw new InvalidOperationException("Python API should not be called."));

        using var factory = new TestApiFactory(handler);
        using var client = factory.CreateClient();

        using (var scope = factory.Services.CreateScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<HistoryDbContext>();
            db.QueryHistory.AddRange(
                new QueryHistoryEntry { Question = "Q1", Route = "sql", Succeeded = true, ResponseTimeMs = 400 },
                new QueryHistoryEntry { Question = "Q2", Route = "sql", Succeeded = true, ResponseTimeMs = 50 },
                new QueryHistoryEntry { Question = "Q3", Route = "document", Succeeded = true, ResponseTimeMs = 120 }
            );
            await db.SaveChangesAsync();
        }

        var summary = await client.GetFromJsonAsync<HistorySummaryResponse>("/api/history/summary");

        Assert.NotNull(summary);
        Assert.Equal(3, summary.TotalQuestions);
        Assert.Equal(3, summary.SuccessfulQuestions);
        Assert.Equal(0, summary.FailedQuestions);
        Assert.Equal(0, summary.FeedbackCount);
        Assert.Null(summary.PercentCorrect);
        Assert.Equal("not measured yet", summary.PercentCorrectDisplay);
        Assert.Equal(120.0, summary.MedianResponseTimeMs);
    }

    [Fact]
    public async Task GetSummary_IgnoresFailedQuestions_ForFeedbackAndEvenMedian()
    {
        var handler = new FakePythonHandler((_, _) =>
            throw new InvalidOperationException("Python API should not be called."));

        using var factory = new TestApiFactory(handler);
        using var client = factory.CreateClient();

        using (var scope = factory.Services.CreateScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<HistoryDbContext>();
            db.QueryHistory.AddRange(
                new QueryHistoryEntry { Question = "Q1", Route = "sql", Succeeded = true, ResponseTimeMs = 900, Feedback = "correct" },
                new QueryHistoryEntry { Question = "Q2", Route = "sql", Succeeded = true, ResponseTimeMs = 50, Feedback = "correct" },
                new QueryHistoryEntry { Question = "Q3", Route = "sql", Succeeded = true, ResponseTimeMs = 200, Feedback = "wrong", FeedbackReason = "wrong_sql" },
                new QueryHistoryEntry { Question = "Q4", Route = "document", Succeeded = true, ResponseTimeMs = 100, Feedback = null },
                // Failed rows (even if a legacy row had feedback) must be excluded from feedback and median
                new QueryHistoryEntry { Question = "F1", Route = "unknown", Succeeded = false, ResponseTimeMs = 5000, Feedback = "wrong" },
                new QueryHistoryEntry { Question = "F2", Route = "unknown", Succeeded = false, ResponseTimeMs = 9000, Feedback = null }
            );
            await db.SaveChangesAsync();
        }

        // 6 total (4 successful, 2 failed)
        // Successful feedback: 3 entries (2 correct, 1 wrong -> 66.7%)
        // Successful response times sorted: [50, 100, 200, 900] -> even median = (100 + 200) / 2 = 150.0
        var summary = await client.GetFromJsonAsync<HistorySummaryResponse>("/api/history/summary");

        Assert.NotNull(summary);
        Assert.Equal(6, summary.TotalQuestions);
        Assert.Equal(4, summary.SuccessfulQuestions);
        Assert.Equal(2, summary.FailedQuestions);
        Assert.Equal(3, summary.FeedbackCount);
        Assert.Equal(66.7, summary.PercentCorrect);
        Assert.Equal("66.7%", summary.PercentCorrectDisplay);
        Assert.Equal(150.0, summary.MedianResponseTimeMs);
    }

    [Fact]
    public async Task GetSummary_WithOnlyFailedQuestions_ReturnsNotMeasuredYetAndNullMedian()
    {
        var handler = new FakePythonHandler((_, _) =>
            throw new InvalidOperationException("Python API should not be called."));

        using var factory = new TestApiFactory(handler);
        using var client = factory.CreateClient();

        using (var scope = factory.Services.CreateScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<HistoryDbContext>();
            db.QueryHistory.AddRange(
                new QueryHistoryEntry { Question = "F1", Route = "unknown", Succeeded = false, ResponseTimeMs = 1200 },
                new QueryHistoryEntry { Question = "F2", Route = "unknown", Succeeded = false, ResponseTimeMs = 2400 }
            );
            await db.SaveChangesAsync();
        }

        var summary = await client.GetFromJsonAsync<HistorySummaryResponse>("/api/history/summary");

        Assert.NotNull(summary);
        Assert.Equal(2, summary.TotalQuestions);
        Assert.Equal(0, summary.SuccessfulQuestions);
        Assert.Equal(2, summary.FailedQuestions);
        Assert.Equal(0, summary.FeedbackCount);
        Assert.Null(summary.PercentCorrect);
        Assert.Equal("not measured yet", summary.PercentCorrectDisplay);
        Assert.Null(summary.MedianResponseTimeMs);
    }
}

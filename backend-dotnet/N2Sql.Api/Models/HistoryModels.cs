using System.ComponentModel.DataAnnotations;

namespace N2Sql.Api.Models;

public static class FeedbackReasons
{
    public static readonly string[] Allowed =
    [
        "wrong_sql",
        "wrong_answer",
        "wrong_source",
        "incomplete",
        "other"
    ];
}

public record FeedbackRequest
{
    [Required(ErrorMessage = "Rating is required.")]
    public string Rating { get; init; } = string.Empty;

    public string? Reason { get; init; }
}

public record HistoryItemDto(
    int Id,
    DateTime CreatedAtUtc,
    string Question,
    string Route,
    string? GeneratedSql,
    bool Succeeded,
    long ResponseTimeMs,
    string? Feedback,
    string? FeedbackReason,
    DateTime? FeedbackAtUtc)
{
    public static HistoryItemDto FromEntity(QueryHistoryEntry entry) => new(
        entry.Id,
        entry.CreatedAtUtc,
        entry.Question,
        entry.Route,
        entry.GeneratedSql,
        entry.Succeeded,
        entry.ResponseTimeMs,
        entry.Feedback,
        entry.FeedbackReason,
        entry.FeedbackAtUtc);
}

public record HistoryPageResponse(
    List<HistoryItemDto> Items,
    int Page,
    int PageSize,
    int TotalCount,
    int TotalPages);

public record HistorySummaryResponse(
    int TotalQuestions,
    int SuccessfulQuestions,
    int FailedQuestions,
    int FeedbackCount,
    double? PercentCorrect,
    string PercentCorrectDisplay,
    double? MedianResponseTimeMs);

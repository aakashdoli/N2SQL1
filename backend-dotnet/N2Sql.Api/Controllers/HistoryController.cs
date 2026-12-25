using Microsoft.AspNetCore.Mvc;
using Microsoft.EntityFrameworkCore;
using N2Sql.Api.Data;
using N2Sql.Api.Models;

namespace N2Sql.Api.Controllers;

[ApiController]
[Route("api/history")]
public class HistoryController : ControllerBase
{
    private const int MaxPageSize = 50;
    private readonly HistoryDbContext _db;

    public HistoryController(HistoryDbContext db)
    {
        _db = db;
    }

    [HttpGet]
    public async Task<IActionResult> GetHistory(
        [FromQuery] int page = 1,
        [FromQuery] int pageSize = 20,
        CancellationToken ct = default)
    {
        var safePage = Math.Max(1, page);
        var safePageSize = Math.Clamp(pageSize, 1, MaxPageSize);

        var totalCount = await _db.QueryHistory.AsNoTracking().CountAsync(ct);
        var totalPages = totalCount == 0
            ? 0
            : (int)Math.Ceiling(totalCount / (double)safePageSize);

        var entries = await _db.QueryHistory
            .AsNoTracking()
            .OrderByDescending(e => e.CreatedAtUtc)
            .ThenByDescending(e => e.Id)
            .Skip((safePage - 1) * safePageSize)
            .Take(safePageSize)
            .ToListAsync(ct);

        var items = entries.Select(HistoryItemDto.FromEntity).ToList();
        return Ok(new HistoryPageResponse(items, safePage, safePageSize, totalCount, totalPages));
    }

    [HttpPost("{id:int}/feedback")]
    public async Task<IActionResult> SubmitFeedback(
        int id,
        [FromBody] FeedbackRequest request,
        CancellationToken ct = default)
    {
        var rating = request.Rating?.Trim().ToLowerInvariant();
        if (rating is not ("correct" or "wrong"))
        {
            return BadRequest(new ErrorResponse("Rating must be 'correct' or 'wrong'."));
        }

        var reason = string.IsNullOrWhiteSpace(request.Reason)
            ? null
            : request.Reason.Trim().ToLowerInvariant();

        if (rating == "correct" && reason is not null)
        {
            return BadRequest(new ErrorResponse("Reason is only allowed when rating is 'wrong'."));
        }

        if (rating == "wrong" && reason is not null && !FeedbackReasons.Allowed.Contains(reason))
        {
            return BadRequest(new ErrorResponse(
                $"Reason must be one of: {string.Join(", ", FeedbackReasons.Allowed)}."));
        }

        var entry = await _db.QueryHistory.FindAsync([id], ct);
        if (entry is null)
        {
            return NotFound(new ErrorResponse($"History entry {id} was not found."));
        }

        entry.Feedback = rating;
        entry.FeedbackReason = reason;
        entry.FeedbackAtUtc = DateTime.UtcNow;

        await _db.SaveChangesAsync(ct);

        return Ok(HistoryItemDto.FromEntity(entry));
    }

    [HttpGet("summary")]
    public async Task<IActionResult> GetSummary(CancellationToken ct = default)
    {
        var rows = await _db.QueryHistory
            .AsNoTracking()
            .Select(e => new { e.Feedback, e.ResponseTimeMs })
            .ToListAsync(ct);

        var totalQuestions = rows.Count;
        var feedbackRows = rows.Where(r => r.Feedback is not null).ToList();
        var feedbackCount = feedbackRows.Count;

        double? percentCorrect = null;
        var percentCorrectDisplay = "not measured yet";

        if (feedbackCount > 0)
        {
            var correctCount = feedbackRows.Count(r => r.Feedback == "correct");
            percentCorrect = Math.Round((correctCount * 100.0) / feedbackCount, 1);
            percentCorrectDisplay = $"{percentCorrect:0.#}%";
        }

        double? medianResponseTimeMs = null;
        if (totalQuestions > 0)
        {
            var sortedTimes = rows
                .Select(r => r.ResponseTimeMs)
                .OrderBy(ms => ms)
                .ToList();

            var middle = sortedTimes.Count / 2;
            medianResponseTimeMs = sortedTimes.Count % 2 == 1
                ? sortedTimes[middle]
                : (sortedTimes[middle - 1] + sortedTimes[middle]) / 2.0;
        }

        return Ok(new HistorySummaryResponse(
            totalQuestions,
            feedbackCount,
            percentCorrect,
            percentCorrectDisplay,
            medianResponseTimeMs));
    }
}

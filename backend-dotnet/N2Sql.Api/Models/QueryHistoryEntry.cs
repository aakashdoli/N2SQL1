using System.ComponentModel.DataAnnotations;

namespace N2Sql.Api.Models;

public class QueryHistoryEntry
{
    public int Id { get; set; }

    public DateTime CreatedAtUtc { get; set; } = DateTime.UtcNow;

    [Required]
    [MaxLength(2000)]
    public string Question { get; set; } = string.Empty;

    [Required]
    [MaxLength(32)]
    public string Route { get; set; } = "unknown";

    public string? GeneratedSql { get; set; }

    public bool Succeeded { get; set; }

    public long ResponseTimeMs { get; set; }

    [MaxLength(16)]
    public string? Feedback { get; set; }

    [MaxLength(32)]
    public string? FeedbackReason { get; set; }

    public DateTime? FeedbackAtUtc { get; set; }
}

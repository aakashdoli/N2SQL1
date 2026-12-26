using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Storage.ValueConversion;
using N2Sql.Api.Models;

namespace N2Sql.Api.Data;

public class HistoryDbContext : DbContext
{
    public HistoryDbContext(DbContextOptions<HistoryDbContext> options)
        : base(options)
    {
    }

    public DbSet<QueryHistoryEntry> QueryHistory => Set<QueryHistoryEntry>();

    protected override void OnModelCreating(ModelBuilder modelBuilder)
    {
        // SQLite stores DateTime as text without a timezone marker, so restore DateTimeKind.Utc on read
        // to ensure JSON responses always include the trailing "Z".
        var utcConverter = new ValueConverter<DateTime, DateTime>(
            v => v.Kind == DateTimeKind.Utc ? v : v.ToUniversalTime(),
            v => DateTime.SpecifyKind(v, DateTimeKind.Utc));

        var nullableUtcConverter = new ValueConverter<DateTime?, DateTime?>(
            v => v.HasValue ? (v.Value.Kind == DateTimeKind.Utc ? v.Value : v.Value.ToUniversalTime()) : null,
            v => v.HasValue ? DateTime.SpecifyKind(v.Value, DateTimeKind.Utc) : null);

        modelBuilder.Entity<QueryHistoryEntry>(entity =>
        {
            entity.HasKey(e => e.Id);
            entity.HasIndex(e => e.CreatedAtUtc);
            entity.Property(e => e.CreatedAtUtc).HasConversion(utcConverter);
            entity.Property(e => e.FeedbackAtUtc).HasConversion(nullableUtcConverter);
        });
    }
}

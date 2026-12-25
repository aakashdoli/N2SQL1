using Microsoft.EntityFrameworkCore;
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
        modelBuilder.Entity<QueryHistoryEntry>(entity =>
        {
            entity.HasKey(e => e.Id);
            entity.HasIndex(e => e.CreatedAtUtc);
        });
    }
}

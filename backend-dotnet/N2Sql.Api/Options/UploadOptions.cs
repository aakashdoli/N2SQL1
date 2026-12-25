namespace N2Sql.Api.Options;

public class UploadOptions
{
    public const string SectionName = "Uploads";

    // Default: 10 MB
    public long MaxFileSizeBytes { get; set; } = 10 * 1024 * 1024;
}

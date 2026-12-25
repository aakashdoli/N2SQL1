namespace N2Sql.Api.Options;

public class PythonApiOptions
{
    public const string SectionName = "PythonApi";

    public string BaseUrl { get; set; } = "http://127.0.0.1:8001";

    public int TimeoutSeconds { get; set; } = 60;
}

using System.ComponentModel.DataAnnotations;
using System.Text.Json.Serialization;

namespace N2Sql.Api.Models;

public record ChatRequest
{
    [Required(ErrorMessage = "Question is required.")]
    [StringLength(2000, MinimumLength = 1, ErrorMessage = "Question must be between 1 and 2,000 characters.")]
    public string Question { get; init; } = string.Empty;

    public string Mode { get; init; } = "auto";

    public string Provider { get; init; } = "gemini";

    public string? Model { get; init; }
}

public record PythonQueryPayload(
    [property: JsonPropertyName("question")] string Question,
    [property: JsonPropertyName("mode")] string Mode,
    [property: JsonPropertyName("provider")] string Provider,
    [property: JsonPropertyName("model")] string? Model
);

public record ErrorResponse(string Error);

public record PythonProxyResult(int StatusCode, string JsonBody);

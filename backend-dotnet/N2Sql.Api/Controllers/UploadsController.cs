using Microsoft.AspNetCore.Mvc;
using Microsoft.Extensions.Options;
using N2Sql.Api.Models;
using N2Sql.Api.Options;
using N2Sql.Api.Services;

namespace N2Sql.Api.Controllers;

[ApiController]
[Route("api")]
public class UploadsController : ControllerBase
{
    private static readonly HashSet<string> AllowedDatabaseExtensions =
        new(StringComparer.OrdinalIgnoreCase) { ".csv", ".db", ".sqlite", ".sqlite3" };

    private readonly PythonAiClient _pythonClient;
    private readonly UploadOptions _uploadOptions;

    public UploadsController(
        PythonAiClient pythonClient,
        IOptions<UploadOptions> uploadOptions)
    {
        _pythonClient = pythonClient;
        _uploadOptions = uploadOptions.Value;
    }

    [HttpPost("documents/upload")]
    public async Task<IActionResult> UploadDocument(
        IFormFile? file,
        [FromForm] bool replace = true,
        CancellationToken ct = default)
    {
        var validationError = ValidateUpload(file, new[] { ".pdf" }, "PDF");
        if (validationError is not null)
        {
            return validationError;
        }

        var result = await _pythonClient.UploadDocumentAsync(file!, replace, ct);
        return ToJsonResult(result);
    }

    [HttpDelete("documents/{sourceName}")]
    public async Task<IActionResult> DeleteDocument(string sourceName, CancellationToken ct)
    {
        if (string.IsNullOrWhiteSpace(sourceName)
            || sourceName.Contains("..")
            || sourceName.Contains('/')
            || sourceName.Contains('\\'))
        {
            return BadRequest(new ErrorResponse("Invalid document name."));
        }

        var result = await _pythonClient.DeleteDocumentAsync(sourceName, ct);
        return ToJsonResult(result);
    }

    [HttpPost("database/upload")]
    public async Task<IActionResult> UploadDatabase(
        IFormFile? file,
        [FromForm(Name = "table_name")] string? tableName = null,
        CancellationToken ct = default)
    {
        var validationError = ValidateUpload(file, AllowedDatabaseExtensions, "CSV or SQLite database");
        if (validationError is not null)
        {
            return validationError;
        }

        var result = await _pythonClient.UploadDatabaseAsync(file!, tableName, ct);
        return ToJsonResult(result);
    }

    [HttpDelete("database")]
    public async Task<IActionResult> DeleteDatabase(CancellationToken ct)
    {
        var result = await _pythonClient.DeleteDatabaseAsync(ct);
        return ToJsonResult(result);
    }

    private IActionResult? ValidateUpload(
        IFormFile? file,
        IEnumerable<string> allowedExtensions,
        string label)
    {
        if (file is null || file.Length == 0)
        {
            return BadRequest(new ErrorResponse($"Please upload a non-empty {label} file."));
        }

        if (file.Length > _uploadOptions.MaxFileSizeBytes)
        {
            var maxMb = Math.Max(1, _uploadOptions.MaxFileSizeBytes / (1024 * 1024));
            return StatusCode(
                StatusCodes.Status413PayloadTooLarge,
                new ErrorResponse($"File is too large. Maximum allowed size is {maxMb} MB.")
            );
        }

        var extension = Path.GetExtension(file.FileName);
        if (string.IsNullOrEmpty(extension)
            || !allowedExtensions.Contains(extension, StringComparer.OrdinalIgnoreCase))
        {
            var allowedList = string.Join(", ", allowedExtensions);
            return BadRequest(new ErrorResponse($"Unsupported file type. Allowed extensions: {allowedList}."));
        }

        return null;
    }

    private static ContentResult ToJsonResult(PythonProxyResult result) =>
        new()
        {
            StatusCode = result.StatusCode,
            Content = result.JsonBody,
            ContentType = "application/json"
        };
}

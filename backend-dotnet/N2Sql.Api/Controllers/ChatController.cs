using Microsoft.AspNetCore.Mvc;
using N2Sql.Api.Models;
using N2Sql.Api.Services;

namespace N2Sql.Api.Controllers;

[ApiController]
[Route("api")]
public class ChatController : ControllerBase
{
    private readonly PythonAiClient _pythonClient;

    public ChatController(PythonAiClient pythonClient)
    {
        _pythonClient = pythonClient;
    }

    [HttpGet("status")]
    public async Task<IActionResult> GetStatus(CancellationToken ct)
    {
        var result = await _pythonClient.GetStatusAsync(ct);
        return ToJsonResult(result);
    }

    [HttpPost("chat")]
    public async Task<IActionResult> Chat([FromBody] ChatRequest request, CancellationToken ct)
    {
        var trimmed = request.Question?.Trim() ?? string.Empty;
        if (trimmed.Length == 0 || trimmed.Length > 2000)
        {
            return BadRequest(new ErrorResponse("Question must be between 1 and 2,000 characters."));
        }

        var result = await _pythonClient.QueryAsync(request, ct);
        return ToJsonResult(result);
    }

    private static ContentResult ToJsonResult(PythonProxyResult result) =>
        new()
        {
            StatusCode = result.StatusCode,
            Content = result.JsonBody,
            ContentType = "application/json"
        };
}

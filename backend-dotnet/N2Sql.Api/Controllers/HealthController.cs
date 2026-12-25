using Microsoft.AspNetCore.Mvc;

namespace N2Sql.Api.Controllers;

[ApiController]
public class HealthController : ControllerBase
{
    [HttpGet("healthz")]
    public IActionResult GetHealth()
    {
        return Ok(new { status = "ok" });
    }
}

namespace Hestia.WebUI.Controllers;

using Microsoft.AspNetCore.Mvc;
using Hestia.WebUI.Models;
using Hestia.WebUI.Services;

[ApiController]
[Route("api/webui/sessions")]
public class SessionController : ControllerBase
{
    private readonly SessionManager _sessionManager;
    private readonly ILogger<SessionController> _logger;

    public SessionController(
        SessionManager sessionManager,
        ILogger<SessionController> logger)
    {
        _sessionManager = sessionManager;
        _logger = logger;
    }

    [HttpGet("current")]
    public IActionResult GetCurrent()
    {
        return Ok(new SessionInfo(_sessionManager.GetSession()));
    }

    public record OpenBody(string? SessionId);

    /// <summary>A conversation of the history is on screen: from now on it is the current one.</summary>
    [HttpPost("open")]
    public IActionResult Open([FromBody] OpenBody body)
    {
        var id = body.SessionId?.Trim() ?? "";
        if (id.Length is 0 or > 200) return BadRequest(new { detail = "sessionId required" });
        _sessionManager.SelectSession(id);
        return Ok(new SessionInfo(id));
    }

    [HttpPost("clear")]
    public IActionResult Clear()
    {
        var newId = _sessionManager.ResetSession();
        _logger.LogInformation("event=webui_session_cleared");
        return Ok(new SessionCleared("ok", newId));
    }
}

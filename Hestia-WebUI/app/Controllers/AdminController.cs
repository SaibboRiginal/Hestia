namespace Hestia.WebUI.Controllers;

using System.Net;
using System.Security.Cryptography;
using System.Text;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.Filters;
using Hestia.WebUI.Services;

/// <summary>
/// Admin guard. Port 19015 is published and tunneled by Cloudflare, so "internal only"
/// must be enforced: with <c>WEBUI_ADMIN_SECRET</c> set, the header
/// <c>X-WebUI-Admin-Secret</c> must match; without it, only direct requests from
/// this container or the ones beside it (never the home network: 19015 is open there)
/// that did not come through a proxy/tunnel are accepted.
/// </summary>
public sealed class AdminGuardAttribute : ActionFilterAttribute
{
    public override void OnActionExecuting(ActionExecutingContext context)
    {
        var req = context.HttpContext.Request;
        var secret = Environment.GetEnvironmentVariable("WEBUI_ADMIN_SECRET") ?? "";
        bool allowed;
        if (secret.Length > 0)
        {
            var given = req.Headers["X-WebUI-Admin-Secret"].FirstOrDefault() ?? "";
            allowed = CryptographicOperations.FixedTimeEquals(
                Encoding.UTF8.GetBytes(given), Encoding.UTF8.GetBytes(secret));
        }
        else
        {
            allowed = !LocalAccess.HasProxyHeaders(req) && LocalAccess.SameOrHomeOrigin(req) && LocalAccess.IsInside(context.HttpContext.Connection.RemoteIpAddress);
        }
        if (!allowed)
            context.Result = new ObjectResult(new { error = "admin endpoint: forbidden" }) { StatusCode = 403 };
    }
}

/// <summary>
/// Internal-network guard for service-to-service callbacks reached through Hub (e.g. Hermes
/// → <c>/api/notify</c>): only direct requests from the containers of Hestia that did not
/// come through a proxy/tunnel. No shared secret (Hub routes plain envelopes).
/// </summary>
public sealed class InternalNetworkGuardAttribute : ActionFilterAttribute
{
    public override void OnActionExecuting(ActionExecutingContext context)
    {
        var req = context.HttpContext.Request;
        if (LocalAccess.HasProxyHeaders(req) || !LocalAccess.SameOrHomeOrigin(req) || !LocalAccess.IsInside(context.HttpContext.Connection.RemoteIpAddress))
            context.Result = new ObjectResult(new { error = "internal endpoint: forbidden" }) { StatusCode = 403 };
    }
}

/// <summary>
/// Admin API for WebUI token lifecycle management + public URL.
/// Guarded by <see cref="AdminGuardAttribute"/> (internal network or shared secret) — NOT routed through Hub.
/// Called directly by Telegram at http://hestia_webui:19015.
/// </summary>
[ApiController]
[AdminGuard]
[Route("api/webui/admin")]
public class AdminController : ControllerBase
{
    private readonly TokenManager _tokenManager;
    private readonly HubClient _hubClient;
    private readonly PublicUrlService _publicUrl;
    private readonly WayFromOutside _way;
    private readonly DeviceRegistry _devices;
    private readonly ILogger<AdminController> _logger;

    public AdminController(
        TokenManager tokenManager,
        HubClient hubClient,
        PublicUrlService publicUrl,
        WayFromOutside way,
        DeviceRegistry devices,
        ILogger<AdminController> logger)
    {
        _tokenManager = tokenManager;
        _hubClient = hubClient;
        _publicUrl = publicUrl;
        _way = way;
        _devices = devices;
        _logger = logger;
    }

    [HttpPost("generate-token")]
    public IActionResult GenerateToken([FromQuery] double? lifetimeHours = null)
    {
        // From the first recognised device on a code opens nothing: whoever asks is told, instead of given a dead link.
        if (_devices.Closed) return Ok(new { closed = true });
        var token = _tokenManager.GenerateToken();
        var hours = lifetimeHours is > 0 and <= 24 * 366 ? lifetimeHours.Value : 72;
        _tokenManager.SetActiveToken(token, hours);

        var status = _tokenManager.GetTokenStatus();
        var publicUrl = _publicUrl.GetPublicUrl();

        _logger.LogInformation("event=webui_admin_token_generated hours={Hours}", hours);

        return Ok(new
        {
            token,
            public_url = publicUrl,
            expires_at = status.ExpiresAt,
            expires_in_seconds = status.RemainingSeconds,
            lifetime_hours = hours,
        });
    }

    [HttpPost("revoke-token")]
    public IActionResult RevokeToken()
    {
        _tokenManager.RevokeToken();
        _logger.LogInformation("event=webui_admin_token_revoked");
        return Ok(new { status = "revoked" });
    }

    [HttpGet("token-status")]
    public IActionResult TokenStatus()
    {
        var status = _tokenManager.GetTokenStatus();
        return Ok(new
        {
            active = status.Active,
            created_at = status.CreatedAt,
            expires_at = status.ExpiresAt,
            remaining_seconds = status.RemainingSeconds,
            remaining_hours = status.RemainingHours,
        });
    }

    /// <summary>«Connect me» on Telegram: opens the way from outside home, tells the devices, gives the link for the app.
    /// <c>ready</c> false = still opening (the first time it downloads a program).</summary>
    [HttpPost("connect")]
    public async Task<IActionResult> Connect()
    {
        var url = await _way.OpenAsync(TimeSpan.FromSeconds(45));
        if (url.Length == 0) return Ok(new { ready = false, link = "", told = false });
        var word = _way.Word(url);
        return Ok(new { ready = true, link = WayFromOutside.AppLink(word, await _way.HomeAsync()), told = await _way.TellDevicesAsync(word) });
    }

    /// <summary>Get the current public-facing URL (auto-detected from Cloudflare tunnel).</summary>
    [HttpGet("public-url")]
    public IActionResult GetPublicUrl()
    {
        var url = _publicUrl.GetPublicUrl();
        return Ok(new
        {
            public_url = url,
            detected = url is not null,
        });
    }

    /// <summary>Manually set the public URL (e.g. from a startup script).</summary>
    [HttpPost("public-url")]
    public IActionResult SetPublicUrl([FromBody] SetPublicUrlRequest req)
    {
        if (!Uri.TryCreate(req.Url?.Trim(), UriKind.Absolute, out var u) || u.Scheme is not ("http" or "https"))
            return BadRequest(new { error = "url must be a full http(s) address" });

        _publicUrl.SetPublicUrl(req.Url!.Trim());
        _logger.LogInformation("event=public_url_manual_set url={Url}", LogText.Line(req.Url));

        return Ok(new { public_url = req.Url, detected = true });
    }
}

public record SetPublicUrlRequest(string Url);

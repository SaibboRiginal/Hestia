namespace Hestia.WebUI.Controllers;

using Microsoft.AspNetCore.Mvc;
using Hestia.WebUI.Services;

/// <summary>
/// The phone that says «I am home» (docs/work/2027-01-01-everything-from-the-page §3.4): a program on the phone opens one
/// link, with its own key inside. The key is checked by who keeps it (Hecate) and opens nothing else.
/// </summary>
[ApiController]
[Route("api/webui/phone")]
public class PhoneController : ControllerBase
{
    private const int Longest = 1000;
    private static readonly string[] Facts = { "home", "charging", "battery", "wifi", "app", "title", "text" };
    private readonly HubClient _hub;

    public PhoneController(HubClient hub) { _hub = hub; }

    [HttpGet("{key:minlength(24):maxlength(64)}")]
    public async Task<IActionResult> Tell(string key)
    {
        var said = Facts.Where(f => Request.Query.ContainsKey(f))
            .ToDictionary(f => f, f => Request.Query[f].ToString() is var v && v.Length > Longest ? v[..Longest] : v);
        if (said.Count == 0) return BadRequest(new { status = "nothing" });
        said["type"] = said.ContainsKey("app") ? "notification" : "state";
        Response.Headers.CacheControl = "no-store";
        var (status, _) = await _hub.RouteRawAsync("hecate", "/api/gateway/phone/push", HttpMethod.Post, said,
            headers: new() { ["X-Hestia-Phone-Token"] = key });
        return StatusCode(status, new { status = status < 400 ? "ok" : "refused" });
    }
}

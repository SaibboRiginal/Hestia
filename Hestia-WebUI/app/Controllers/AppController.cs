namespace Hestia.WebUI.Controllers;

using System.Text.Json;
using Microsoft.AspNetCore.Mvc;
using Hestia.WebUI.Services;

/// <summary>For the app of phone and tablet (Hestia-WebUI/phone-app, dossier 2026-12-24-app-on-phone-and-tablet):
/// is it really my Hestia, which pages it has, where it answers outside home.</summary>
[ApiController]
[Route("api/webui/app")]
public class AppController : ControllerBase
{
    private readonly DeviceRegistry _devices;
    private readonly AppFiles _files;
    private readonly WayFromOutside _way;

    public AppController(DeviceRegistry devices, AppFiles files, WayFromOutside way)
    { _devices = devices; _files = files; _way = way; }

    /// <summary>Open: a question only the real Hestia can answer. It signs the caller's words together with the address
    /// it was asked at, so another computer that calls itself «hestia.local» cannot pass the question on.</summary>
    [HttpGet("about")]
    public IActionResult About([FromQuery] string? ask) => ask is { Length: >= 16 and <= 64 }
        ? Ok(_devices.Seal(new { kind = "here", ask, host = Request.Host.Value ?? "", version = _files.Version, time = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() }).With(_devices.PublicKey))
        : BadRequest(new { detail = "ask: 16 to 64 characters" });

    /// <summary>Open like the files it lists (the site's own pages, no data).</summary>
    [HttpGet("files")]
    public IActionResult Files() => Ok(_devices.Seal(new { kind = "files", version = _files.Version, files = _files.Files }).With(_devices.PublicKey));

    /// <summary>For a recognised device: the address outside home, when the way is open, and the bot that opens it.</summary>
    [HttpGet("way")]
    public async Task<IActionResult> Way()
    {
        var url = await _way.UrlAsync();
        return Ok(new { way = url.Length > 0 ? _way.Seal(url) : null, bot = await _way.BotAsync() });
    }

    /// <summary>Opened from home, before going out.</summary>
    [HttpPost("way")]
    public async Task<IActionResult> OpenWay()
    {
        var url = await _way.OpenAsync(TimeSpan.FromSeconds(40));
        return Ok(new { way = url.Length > 0 ? _way.Seal(url) : null, bot = await _way.BotAsync() });
    }
}

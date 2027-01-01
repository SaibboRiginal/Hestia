namespace Hestia.WebUI.Controllers;

using Microsoft.AspNetCore.Mvc;
using Hestia.WebUI.Services;

/// <summary>
/// The file that links a Windows computer (docs/work/2027-01-01-everything-from-the-page §3.3): address and code are inside,
/// nothing to type. Open, because the other computer is not a recognised device: the file holds only the code that was
/// written in the page, and the Hub checks it when the file runs (one use, five tries). Only from home.
/// </summary>
[ApiController]
[Route("api/webui/link")]
public class LinkController : ControllerBase
{
    private const string Script = "https://raw.githubusercontent.com/SaibboRiginal/Hestia/main/install.ps1";
    private readonly HomeCertificate _home;
    private readonly DeviceAccess _access;

    public LinkController(HomeCertificate home, DeviceAccess access) { _home = home; _access = access; }

    /// <summary><c>what=all</c> = also voice and models on its graphics card, otherwise it only reads sites and listings.</summary>
    [HttpGet("file")]
    public IActionResult ToLink([FromQuery] string? code, [FromQuery] string? what, [FromQuery] string? lang)
    {
        var host = Request.Host.Host;
        if (!_access.AtHome(HttpContext) || !LocalAccess.IsHomeHost(host) || host.Any(c => !char.IsAsciiLetterOrDigit(c) && c is not ('.' or '-')))
            return NotFound(new { detail = Texts.Tr("A computer is linked from the network of your home") });
        if (host == "localhost" || host.StartsWith("127."))
            return BadRequest(new { detail = Texts.Tr("I live on this computer: open this page on the one you want to link") });
        var digits = string.Concat((code ?? "").Where(char.IsAsciiDigit));
        if (digits.Length != 6) return BadRequest(new { detail = Texts.Tr("The code has six digits") });
        var language = lang is { Length: 2 } && lang.All(char.IsAsciiLetterLower) ? lang : "en";
        var extra = what == "all" ? "-NoPage" : "-Helper";
        var lines = new[] { "title Hestia", $"echo {WindowsFile.Say("I link this computer to Hestia.")}" }
            .Concat(_home.Ready ? WindowsFile.Trust(_home) : Array.Empty<string>())
            .Concat(new[]
            {
                $"set \"HESTIA_LANG={language}\"",
                "powershell -NoProfile -ExecutionPolicy Bypass -Command \"[Net.ServicePointManager]::SecurityProtocol = 'Tls12'; "
                    + $"& ([scriptblock]::Create((irm {Script}))) -Join {digits} -Central {host} {extra}\"",
                "echo.",
                $"echo {WindowsFile.Say("You can close this window and go back to the page of Hestia.")}",
                "pause",
            });
        Response.Headers.CacheControl = "no-store";
        return File(WindowsFile.Bytes(WindowsFile.Of(lines)), "application/octet-stream", "Hestia.cmd");
    }
}

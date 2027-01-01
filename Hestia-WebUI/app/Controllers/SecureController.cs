namespace Hestia.WebUI.Controllers;

using System.Security.Cryptography;
using System.Text;
using Microsoft.AspNetCore.Mvc;
using Hestia.WebUI.Services;

/// <summary>
/// The safe address (docs/work/2027-01-01-everything-from-the-page §3.1): on which port, and the file that makes this
/// computer trust it. Open, because the microphone is missing also on a device not recognised yet; only from home.
/// </summary>
[ApiController]
[Route("api/webui/secure")]
public class SecureController : ControllerBase
{
    private readonly HomeCertificate _home;
    private readonly DeviceAccess _access;

    public SecureController(HomeCertificate home, DeviceAccess access) { _home = home; _access = access; }

    private string Address => HomeCertificate.PublicPort == 443 ? $"https://{Name}/" : $"https://{Name}:{HomeCertificate.PublicPort}/";
    private string Name => Request.Host.Host;

    [HttpGet]
    public IActionResult Where() => Ok(new { ready = _home.Ready && _access.AtHome(HttpContext), port = HomeCertificate.PublicPort });

    /// <summary>The file to open with two clicks: Windows = a small program with the certificate inside (Windows itself asks
    /// «Yes»), Apple = a profile, anything else = the certificate.</summary>
    [HttpGet("file")]
    public IActionResult ToTrust([FromQuery] string? system)
    {
        if (!_home.Ready || !_access.AtHome(HttpContext) || !LocalAccess.IsHomeHost(Name))
            return NotFound(new { detail = Texts.Tr("The safe address works only at home") });
        Response.Headers.CacheControl = "no-store";
        return system switch
        {
            "windows" => File(new UTF8Encoding(false).GetBytes(Windows()), "application/octet-stream", "Hestia.cmd"),
            "apple" => File(Encoding.UTF8.GetBytes(Apple()), "application/x-apple-aspen-config", "Hestia.mobileconfig"),
            _ => File(_home.Root, "application/x-x509-ca-cert", "Hestia.crt"),
        };
    }

    /// <summary>A text inside a .cmd: nothing in a translation can become a command.</summary>
    private static string Say(string english) => string.Concat(Texts.Tr(english).Where(c => !"&|<>^%\"!()\r\n".Contains(c)));

    private string Windows()
    {
        var lines = new List<string> { "@echo off", "chcp 65001 >nul", "title Hestia", "setlocal", "set \"CERT=%TEMP%\\hestia-home.crt\"", "(" };
        lines.AddRange(new[] { "-----BEGIN CERTIFICATE-----" }
            .Concat(Convert.ToBase64String(_home.Root, Base64FormattingOptions.InsertLineBreaks).Split("\r\n"))
            .Append("-----END CERTIFICATE-----").Select(l => $"echo {l}"));
        lines.AddRange(new[]
        {
            ") > \"%CERT%\"",
            $"echo {Say("Windows now asks whether to trust the address of Hestia: press Yes.")}",
            "certutil -user -f -addstore Root \"%CERT%\" >nul",
            "set \"RESULT=%ERRORLEVEL%\"",
            "del \"%CERT%\" >nul 2>&1",
            "if not \"%RESULT%\"==\"0\" (",
            $"  echo {Say("Nothing has changed: open this file again and press Yes.")}",
            "  pause",
            "  exit /b 1",
            ")",
            $"echo {Say("Done: go back to the page of Hestia.")}",
            $"start \"\" \"{Address}secure\"",
            "timeout /t 5 >nul",
        });
        return string.Join("\r\n", lines) + "\r\n";
    }

    private string Apple()
    {
        string Id(string of) => new Guid(SHA256.HashData(_home.Root.Concat(Encoding.UTF8.GetBytes(of)).ToArray()).AsSpan(0, 16)).ToString().ToUpperInvariant();
        string Dict(string type, string id, string more) => $"""
            <key>PayloadType</key><string>{type}</string><key>PayloadVersion</key><integer>1</integer>
            <key>PayloadIdentifier</key><string>home.hestia.{id}</string><key>PayloadUUID</key><string>{Id(id)}</string>
            <key>PayloadDisplayName</key><string>{System.Security.SecurityElement.Escape(_home.Name)}</string>{more}
            """;
        return $"""
            <?xml version="1.0" encoding="UTF-8"?>
            <!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
            <plist version="1.0"><dict>
            {Dict("Configuration", "profile", $"<key>PayloadContent</key><array><dict>{Dict("com.apple.security.root", "certificate",
                $"<key>PayloadContent</key><data>{Convert.ToBase64String(_home.Root)}</data>")}</dict></array>")}
            </dict></plist>
            """;
    }
}

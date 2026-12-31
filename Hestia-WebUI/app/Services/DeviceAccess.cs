namespace Hestia.WebUI.Services;

using System.Security.Cryptography;
using Microsoft.AspNetCore.Http.Features;

/// <summary>Who is behind a request: <c>Device</c> = a recognised device's id, empty for the other ways in.</summary>
public record Entry(string How, string Device = "");

/// <summary>
/// The one place that decides who enters (middleware, chat, /auth/access). In order: a signed request of the app, the
/// secret of a recognised browser or a one-use ticket, a Mini App session of Telegram, and — only until the first
/// device is recognised — the home network and the code of Telegram, as before.
/// </summary>
public class DeviceAccess
{
    public const string Item = "hestia.entry";
    /// <summary>Address of the published phone app (GitHub Pages): the only site, besides home's, whose pages may call.</summary>
    public static readonly string[] AppOrigins = (Environment.GetEnvironmentVariable("WEBUI_APP_ORIGINS") ?? "https://saibboriginal.github.io")
        .Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);

    /// <summary>Where the owner opens the app.</summary>
    public static readonly string AppUrl = Environment.GetEnvironmentVariable("WEBUI_APP_URL") ?? "https://saibboriginal.github.io/Hestia/";

    private readonly DeviceRegistry _devices;
    private readonly TokenManager _tokens;
    private readonly LocalAccess _local;

    public DeviceAccess(DeviceRegistry devices, TokenManager tokens, LocalAccess local) { _devices = devices; _tokens = tokens; _local = local; }

    /// <summary>The secret of a recognised browser, kept in a cookie too. Used only to give it back to the pages (<c>/devices/back</c>)
    /// when they lost it, or when the same address is opened on http and on https: by itself it opens nothing.</summary>
    public const string Cookie = "hestia_device";
    public void Remember(HttpContext c, string token)
    {
        if (!token.StartsWith("d.") || _devices.Opens(c.Request.Cookies[Cookie])) return;
        c.Response.Cookies.Append(Cookie, token, Options(c, TimeSpan.FromDays(400)));
    }
    public static void Forget(HttpContext c) => c.Response.Cookies.Append(Cookie, "", Options(c, TimeSpan.Zero));
    private static CookieOptions Options(HttpContext c, TimeSpan life) => new()
    {
        HttpOnly = true, SameSite = SameSiteMode.Strict, Path = "/api/webui", MaxAge = life,
        Secure = c.Request.IsHttps || c.Request.Headers["X-Forwarded-Proto"] == "https",
    };

    /// <summary>The request comes from the home network, not through the tunnel (whatever the page that sent it).</summary>
    public bool AtHome(HttpContext c) => !LocalAccess.HasProxyHeaders(c.Request) && !_local.IsPublicHost(c) && LocalAccess.IsPrivate(c.Connection.RemoteIpAddress);

    public async Task<Entry?> EnterAsync(HttpContext c, string token)
    {
        var id = c.Request.Headers["X-Device"].FirstOrDefault();
        if (!string.IsNullOrEmpty(id)) return await SignedAsync(c, id) ? new Entry("app", id) : null;
        if (_devices.FromToken(token, AtHome(c)) is { } device) return new Entry("device", device);
        if (!_devices.TelegramStopped && _tokens.ValidateMiniApp(token)) return new Entry("telegram");
        if (_devices.Closed) return null;
        return _local.IsLocal(c) ? new Entry("home") : _tokens.ValidateToken(token) ? new Entry("code") : null;
    }

    private async Task<bool> SignedAsync(HttpContext c, string id)
    {
        if (!_devices.HasKey(id)) return false;       // before reading a body of any size
        string Head(string name) => c.Request.Headers[name].FirstOrDefault() ?? "";
        byte[] hash;
        if (c.Request.ContentLength is > 0 || c.Request.Headers.TransferEncoding.Count > 0)
        {
            c.Request.EnableBuffering();
            hash = await SHA256.HashDataAsync(c.Request.Body, c.RequestAborted);
            c.Request.Body.Position = 0;
        }
        else hash = SHA256.HashData(Array.Empty<byte>());
        // The address exactly as it was sent: decoded and written again it may differ from the signed one.
        var path = c.Features.Get<IHttpRequestFeature>()?.RawTarget ?? "";
        return _devices.FromSignature(id, Head("X-Device-Time"), Head("X-Device-Once"), Head("X-Device-Sign"), c.Request.Method, path, hash, AtHome(c)) is not null;
    }
}

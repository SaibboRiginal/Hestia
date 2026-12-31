namespace Hestia.WebUI.Services;

using System.Text;
using System.Text.Json;

/// <summary>
/// «Connect me» (docs/work/2026-12-24-app-on-phone-and-tablet §3.2): opens the way from outside home and hands its
/// address, that changes at every start, to the devices. The address travels signed: an app follows only its own Hestia.
/// </summary>
public class WayFromOutside
{
    private static readonly TimeSpan Life = TimeSpan.FromDays(30);
    private readonly HubClient _hub;
    private readonly PublicUrlService _public;
    private readonly DeviceRegistry _devices;
    private readonly ILogger<WayFromOutside> _logger;

    public WayFromOutside(HubClient hub, PublicUrlService publicUrl, DeviceRegistry devices, ILogger<WayFromOutside> logger)
    { _hub = hub; _public = publicUrl; _devices = devices; _logger = logger; }

    private static string _bot = "";
    private static DateTime _botAsked;       // without an answer it is not asked again for a minute: the page reads the list often
    /// <summary>The name of the owner's bot; "" = Telegram not linked or not answering.</summary>
    public async Task<string> BotAsync()
    {
        if (_bot.Length > 0 || DateTime.UtcNow - _botAsked < TimeSpan.FromMinutes(1)) return _bot;
        _botAsked = DateTime.UtcNow;
        var (status, answer) = await _hub.RouteRawAsync("telegram", "/api/access", HttpMethod.Get, timeoutSeconds: 5);
        if (status < 400 && answer.ValueKind == JsonValueKind.Object && answer.TryGetProperty("bot", out var b)) _bot = b.GetString() ?? "";
        return _bot;
    }

    /// <summary>The address now, "" when closed or still opening.</summary>
    public async Task<string> UrlAsync()
    {
        if (_public.FixedUrl is { } own) return own;
        var (status, answer) = await _hub.RouteRawAsync("hephaestus", "/api/setup/tunnel", HttpMethod.Get, timeoutSeconds: 10);
        return status < 400 && answer.ValueKind == JsonValueKind.Object && answer.TryGetProperty("url", out var u) ? u.GetString() ?? "" : "";
    }

    /// <summary>Opens it when it is closed and waits for its address; "" = not yet (the first time a program is downloaded).</summary>
    public async Task<string> OpenAsync(TimeSpan wait)
    {
        var url = await UrlAsync();
        if (url.Length > 0) return Known(url);
        var until = DateTime.UtcNow + wait;
        await _hub.RouteRawAsync("hephaestus", "/api/setup/tunnel", HttpMethod.Post, new { on = true }, timeoutSeconds: 30);
        while ((url = await UrlAsync()).Length == 0 && DateTime.UtcNow < until) await Task.Delay(1500);
        _logger.LogInformation("event=way_from_outside_opened ready={Ready}", url.Length > 0);
        return url.Length > 0 ? Known(url) : "";
    }

    private string Known(string url) { _public.SetPublicUrl(url, manual: false); return url.TrimEnd('/'); }

    public Sealed Seal(string url) =>
        _devices.Seal(new { kind = "way", url, until = DateTimeOffset.UtcNow.Add(Life).ToUnixTimeMilliseconds() });

    /// <summary>The address in one word, for a link or a push.</summary>
    public string Word(string url)
    {
        var s = Seal(url);
        return Convert.ToBase64String(Encoding.UTF8.GetBytes(JsonSerializer.Serialize(new { signed = s.Signed, sign = s.Sign }))).Replace('+', '-').Replace('/', '_').TrimEnd('=');
    }

    /// <summary>To the devices with notifications on: the app takes the address from there by itself.</summary>
    public async Task<bool> TellDevicesAsync(string word)
    {
        var (status, answer) = await _hub.RouteRawAsync("hermes", "/api/push/send", HttpMethod.Post, new
        {
            title = Texts.Tr("You are connected"), message = Texts.Tr("The way from outside home is open: tap to go in."),
            link = new { module = "webui", page = "way", @params = new { way = word } },
        }, timeoutSeconds: 20);
        return status < 400 && answer.ValueKind == JsonValueKind.Object && answer.TryGetProperty("sent", out var n) && n.TryGetInt32(out var sent) && sent > 0;
    }
}

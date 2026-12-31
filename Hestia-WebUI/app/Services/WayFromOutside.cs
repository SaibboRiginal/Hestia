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
    private static readonly string ToldFile = Environment.GetEnvironmentVariable("WEBUI_WAY_FILE") ?? "/app/data/way.txt";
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

    /// <summary>Hestia's address in the home network as a number («http://192.168.1.20:19015»), "" when it is not known. Many phones do
    /// not find «hestia.local». Who receives it still checks Hestia's signature there: a number that changed is not followed.</summary>
    public async Task<string> HomeAsync()
    {
        var (status, answer) = await _hub.RouteRawAsync("hephaestus", "/api/setup/address", HttpMethod.Get, timeoutSeconds: 10);
        return status < 400 && answer.ValueKind == JsonValueKind.Object
            && answer.TryGetProperty("lan_ip", out var ip) && ip.ValueKind == JsonValueKind.String
            && System.Net.IPAddress.TryParse(ip.GetString(), out var a) && a.AddressFamily == System.Net.Sockets.AddressFamily.InterNetwork
            ? $"http://{a}:19015" : "";
    }

    /// <summary>The published app, already pointing here: the way from outside in the part of the address that no server sees.</summary>
    public static string AppLink(string word, string home, string language = "")
    {
        var ask = new List<string>();
        if (language.Length > 0) ask.Add("lang=" + Uri.EscapeDataString(language));
        if (home.Length > 0) ask.Add("home=" + Uri.EscapeDataString(home));
        return DeviceAccess.AppUrl + (ask.Count > 0 ? "?" + string.Join("&", ask) : "") + (word.Length > 0 ? "#way=" + word : "");
    }

    /// <summary>The address changes every time the tunnel starts again (a restart of the computer is enough): the apps get the new
    /// one by themselves. Called with the Hub keepalive; it asks the tunnel's own address only when that seems different.</summary>
    public async Task FollowAsync()
    {
        var seen = _public.GetPublicUrl();
        if (string.IsNullOrEmpty(seen) || seen == Told() || !_devices.Devices.Any(d => d.Client == "app" && !d.Blocked)) return;
        var url = (await UrlAsync()).TrimEnd('/');           // from the tunnel, never from what a request said
        if (url.Length == 0 || url == Told()) return;
        if (await PushAsync(Word(url), Texts.Tr("My address from outside home has changed"),
                Texts.Tr("The app on phone and tablet already follows the new one.")) is not { } sent) return;      // Hermes is off: at the next turn
        try { await File.WriteAllTextAsync(ToldFile, url); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { _told = url; _logger.LogWarning("[🔄] event=way_told_not_saved error={Error}", e.Message); }
        _logger.LogInformation("event=way_from_outside_followed devices={Sent}", sent);
    }

    private static string? _told;       // only when the file cannot be written
    private static string Told()
    {
        if (_told is not null) return _told;
        try { return File.Exists(ToldFile) ? File.ReadAllText(ToldFile).Trim() : ""; }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { return ""; }
    }

    /// <summary>To the devices with notifications on: the app takes the address from there by itself.</summary>
    public async Task<bool> TellDevicesAsync(string word) =>
        await PushAsync(word, Texts.Tr("You are connected"), Texts.Tr("The way from outside home is open: tap to go in.")) > 0;

    /// <summary>How many devices got it; null = the messenger did not answer.</summary>
    private async Task<int?> PushAsync(string word, string title, string message)
    {
        var (status, answer) = await _hub.RouteRawAsync("hermes", "/api/push/send", HttpMethod.Post, new
        {
            title, message,
            link = new { module = "webui", page = "way", @params = new { way = word } },
        }, timeoutSeconds: 20);
        if (status >= 400) return null;
        return answer.ValueKind == JsonValueKind.Object && answer.TryGetProperty("sent", out var n) && n.TryGetInt32(out var sent) ? sent : 0;
    }
}

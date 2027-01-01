namespace Hestia.WebUI.Services;

using System.Text.Json;

/// <summary>
/// WebUI's own central settings (Themis), the .NET counterpart of <c>hestia_common.settings_client</c>:
/// declared at start through Hub (<c>POST themis /api/settings/register</c>, answer = stored values),
/// re-asserted hourly (Themis keeps schemas in memory), pushed live by Themis on
/// <c>POST /api/settings/reload</c>. Themis unreachable → defaults (<c>[🔄]</c> log).
/// </summary>
public class WebUISettings
{
    public const string Owner = "webui";
    public const string LocalWithoutTokenKey = "webui.auth.local_without_token";
    public const string TransferRestorePointsKey = "webui.transfer.restore_points";

    private readonly ILogger<WebUISettings> _logger;
    private volatile bool _localWithoutToken = true;
    private volatile int _restorePoints = 5;
    private volatile bool _loaded;

    public WebUISettings(ILogger<WebUISettings> logger) => _logger = logger;

    /// <summary>Home network / localhost may use the WebUI without the access token.</summary>
    public bool LocalWithoutToken => _localWithoutToken;

    public bool Loaded => _loaded;

    /// <summary>Restore points kept by «Export and import» (newest first, older ones deleted).</summary>
    public int TransferRestorePoints => _restorePoints;

    private static readonly object[] Definitions =
    {
        new Dictionary<string, object?>
        {
            ["key"] = LocalWithoutTokenKey,
            ["label"] = "Access without token on the home network",
            ["type"] = "bool",
            ["default"] = true,
            ["group"] = "Access",
            ["help"] = "Until the first device is recognised, at home (local network or localhost) the site opens without a token; " +
                       "from outside home it always asks. Once a device is recognised, every new one asks to enter, also at home.",
            ["apply"] = "live",
            ["scope"] = "system",
            ["oracle"] = "none",   // safety switch: the assistant can't even propose it
            ["advanced"] = false,
            ["order"] = 0,
        },
        new Dictionary<string, object?>
        {
            ["key"] = TransferRestorePointsKey,
            ["label"] = "Restore points to keep",
            ["type"] = "int",
            ["default"] = 5,
            ["min"] = 1,
            ["max"] = 20,
            ["group"] = "Export and import",
            ["help"] = "Before every import {assistant} saves a copy of what will change. It keeps the most " +
                       "recent ones and deletes the others.",
            ["apply"] = "live",
            ["scope"] = "system",
            ["oracle"] = "propose",
            ["advanced"] = false,
            ["order"] = 1,
        },
        // Client plugins (docs/work/2026-10-17-client-plugins §4.6): this client's own configuration of what
        // modules contribute. User scope → Themis layers profile → client "webui"; the frontend writes the
        // client layer. Oracle may only propose (dashboards are confirmed in the chat card).
        UserSetting("webui.plugins.hidden", "Hidden plugins", "list", Array.Empty<string>(), 10,
            "Module pages and widgets hidden in this WebUI (e.g. scout.houses, scout.*). Empty = all visible."),
        UserSetting("webui.plugins.order", "Order of the module pages", "list", Array.Empty<string>(), 11,
            "Order of the module pages in the sidebar."),
        UserSetting("webui.home.quick", "Quick actions on Home", "list", Array.Empty<string>(), 12,
            "Quick actions pinned (★) on Home, in order. Empty = the favourite ones and those due today."),
        UserSetting("webui.dashboards", "Dashboard", "object", new Dictionary<string, object?> { ["dashboards"] = Array.Empty<object>() }, 13,
            "WebUI dashboards: title and module widgets with position, size and params.", oracle: "propose"),
        UserSetting("webui.plugins.prefs", "Plugin preferences", "object", new Dictionary<string, object?>(), 14,
            "Preferences each plugin saves for this WebUI."),
        // Sidebar arranged by the user (docs/work/2026-10-18-core-modules-and-external-mcp §A5): pinned entries move
        // into «Pinned» and leave their own section (the list is computed, never stored twice).
        UserSetting("webui.sidebar.pinned", "Pinned sidebar entries", "list", Array.Empty<string>(), 15,
            "Sidebar entries pinned on top, in order (e.g. app.chat, scout.houses, dash.home)."),
        UserSetting("webui.sidebar.collapsed", "Collapsed sidebar sections", "list", Array.Empty<string>(), 16,
            "Closed sidebar sections (pinned, app, dashboards, modules, system)."),
        // The owner's look, the same on every device (docs/work/2026-12-24-day-in-one-tap §3.1): one prefix, `{}` = never
        // chosen. The app keeps this whole group as its offline copy.
        UserSetting("webui.look.theme", "Colours", "object", new Dictionary<string, object?>(), 20,
            "Colours of the site: {id}, «auto» follows the system.", group: "Look"),
        UserSetting("webui.look.style", "Style", "object", new Dictionary<string, object?>(), 21,
            "Style of the site and the details changed by hand: {style, knobs}.", group: "Look"),
        UserSetting("webui.look.characters", "Characters", "object", new Dictionary<string, object?>(), 22,
            "Size, liveliness and place of the characters: {size, pace, place}.", group: "Look"),
        UserSetting("webui.look.thinking", "Reasoning in the answers", "object", new Dictionary<string, object?>(), 23,
            "How the reasoning is shown: {display: hidden | compact | detailed | live}.", group: "Look"),
        UserSetting("webui.look.notices", "System messages", "object", new Dictionary<string, object?>(), 24,
            "Where and how the messages of the system are shown: {mode, style, groups, toast}.", group: "Look"),
        UserSetting("webui.look.home", "Home", "object", new Dictionary<string, object?>(), 25,
            "Favourite cards of the home and order of the others: {favourites, order}.", oracle: "propose", group: "Look"),
        UserSetting("webui.look.boards", "Blocks of the pages", "object", new Dictionary<string, object?>(), 26,
            "Place and size of the blocks of each page, for each width of the screen: page, then 4, 8 or 12 columns, then a list of block, width, height, own height.", group: "Look"),
    };

    private static Dictionary<string, object?> UserSetting(string key, string label, string type, object? def,
        int order, string help, string oracle = "read", string group = "Plugins and dashboards") => new()
    {
        ["key"] = key, ["label"] = label, ["type"] = type, ["default"] = def, ["group"] = group,
        ["help"] = help, ["apply"] = "live", ["scope"] = "user", ["oracle"] = oracle, ["advanced"] = true, ["technical"] = true,
        ["order"] = order,
    };

    public Dictionary<string, object?> Values() => new()
    {
        [LocalWithoutTokenKey] = _localWithoutToken, [TransferRestorePointsKey] = _restorePoints,
    };

    /// <summary>Declare definitions to Themis and apply the stored values it answers with.</summary>
    public async Task<bool> RegisterAsync(HubClient hub, CancellationToken ct = default)
    {
        var body = new Dictionary<string, object?>
        {
            ["owner"] = Owner, ["definitions"] = Definitions,
            ["presets"] = Array.Empty<object>(), ["effective"] = Values(),
        };
        var (status, payload) = await hub.RouteRawAsync("themis", "/api/settings/register", HttpMethod.Post,
            body: body, timeoutSeconds: 10, ct: ct);
        if (status >= 400 || payload.ValueKind != JsonValueKind.Object)
        {
            _logger.LogWarning("[🔄] event=settings_register_failed owner={Owner} status={Status} fallback=defaults",
                Owner, status);
            return false;
        }
        if (payload.TryGetProperty("values", out var values)) Apply(values);
        _loaded = true;
        _logger.LogInformation("event=settings_registered owner={Owner} definitions={N}", Owner, Definitions.Length);
        return true;
    }

    /// <summary>Apply stored values (missing key = back to default). Returns the changed keys.</summary>
    public List<string> Apply(JsonElement values)
    {
        var changed = new List<string>();
        var next = true;
        if (values.ValueKind == JsonValueKind.Object && values.TryGetProperty(LocalWithoutTokenKey, out var v)
            && v.ValueKind is JsonValueKind.True or JsonValueKind.False)
            next = v.GetBoolean();
        var points = 5;
        if (values.ValueKind == JsonValueKind.Object && values.TryGetProperty(TransferRestorePointsKey, out var rp)
            && rp.ValueKind == JsonValueKind.Number && rp.TryGetInt32(out var n))
            points = Math.Clamp(n, 1, 20);
        if (points != _restorePoints)
        {
            _restorePoints = points;
            changed.Add(TransferRestorePointsKey);
        }
        if (next != _localWithoutToken)
        {
            _localWithoutToken = next;
            changed.Add(LocalWithoutTokenKey);
            _logger.LogInformation("event=settings_applied owner={Owner} keys={Keys} local_without_token={V}",
                Owner, LocalWithoutTokenKey, next);
        }
        return changed;
    }
}

/// <summary>Registers <see cref="WebUISettings"/> on Themis: retry every 60 s until it answers, then hourly.</summary>
public class WebUISettingsRegistrar : BackgroundService
{
    private readonly WebUISettings _settings;
    private readonly IServiceScopeFactory _scopes;
    private readonly ILogger<WebUISettingsRegistrar> _logger;

    public WebUISettingsRegistrar(WebUISettings settings, IServiceScopeFactory scopes,
        ILogger<WebUISettingsRegistrar> logger)
    {
        _settings = settings;
        _scopes = scopes;
        _logger = logger;
    }

    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        while (!stoppingToken.IsCancellationRequested)
        {
            var ok = false;
            try
            {
                using var scope = _scopes.CreateScope();
                ok = await _settings.RegisterAsync(scope.ServiceProvider.GetRequiredService<HubClient>(), stoppingToken);
            }
            catch (Exception ex) when (ex is not OperationCanceledException)
            {
                _logger.LogWarning("[🔄] event=settings_register_failed owner={Owner} error={Error} fallback=defaults",
                    WebUISettings.Owner, ex.Message);
            }
            try { await Task.Delay(ok ? TimeSpan.FromHours(1) : TimeSpan.FromSeconds(60), stoppingToken); }
            catch (OperationCanceledException) { return; }
        }
    }
}

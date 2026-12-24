namespace Hestia.WebUI.Controllers;

using System.Text.Json;
using Microsoft.AspNetCore.Mvc;
using Hestia.WebUI.Models;
using Hestia.WebUI.Services;

/// <summary>
/// Settings → Personal. Tone and personal instructions are central settings shared by every
/// client (Themis <c>oracle.chat.*</c>, scope profile = your defaults; Oracle applies them itself).
/// The reasoning display is a WebUI presentation choice and stays here.
/// </summary>
[ApiController]
[Route("api/webui/settings")]
public class SettingsController : ControllerBase
{
    private const string Tone = "oracle.chat.tone";
    private const string Instructions = "oracle.chat.instructions";
    private static readonly HashSet<string> ValidTones = new() { "warm", "neutral", "direct", "formal" };
    private static readonly HashSet<string> ValidModes = new() { "hidden", "compact", "detailed", "live" };

    private readonly SessionManager _sessionManager;
    private readonly HubClient _hub;
    private readonly ILogger<SettingsController> _logger;

    public SettingsController(SessionManager sessionManager, HubClient hub, ILogger<SettingsController> logger)
    {
        _sessionManager = sessionManager;
        _hub = hub;
        _logger = logger;
    }

    [HttpGet]
    public async Task<IActionResult> Get() =>
        await Read() is { } settings ? Ok(new { settings }) : NotNow();

    /// <summary>The settings as they are saved; null when they cannot be read. Defaults in their place would show the
    /// owner's instructions as empty, and the next save would make them so.</summary>
    private async Task<SessionSettings?> Read()
    {
        var tone = ProfileValue(Tone);
        var instructions = ProfileValue(Instructions);
        await Task.WhenAll(tone, instructions);
        if (tone.Result is null || instructions.Result is null) return null;
        return new SessionSettings(
            Tone: tone.Result.Length > 0 ? tone.Result : "warm",
            CustomPrompt: instructions.Result,
            ThinkingDisplay: _sessionManager.GetSettings().GetValueOrDefault("thinking_display", "compact"));
    }

    private ObjectResult NotNow() => StatusCode(503, new { detail = Texts.Tr("Not available right now") });

    [HttpPut]
    public async Task<IActionResult> Update([FromBody] SettingsUpdateRequest req)
    {
        if (req.Tone is not null)
        {
            var tone = req.Tone.Trim().ToLowerInvariant();
            if (ValidTones.Contains(tone) && !await SetProfile(Tone, tone)) return NotNow();
        }

        if (req.CustomPrompt is not null)
        {
            var text = req.CustomPrompt.Trim();
            if (!(text.Length == 0 ? await ResetProfile(Instructions) : await SetProfile(Instructions, text))) return NotNow();
        }

        if (req.ThinkingDisplay is not null)
        {
            var mode = req.ThinkingDisplay.Trim().ToLowerInvariant();
            if (ValidModes.Contains(mode))
            {
                _sessionManager.SetSetting("thinking_display", mode);
                _logger.LogInformation("event=webui_thinking_display_updated mode={Mode}", LogText.Line(mode));
            }
        }

        return Ok(new { settings = await Read() });   // null = saved, but not readable at this moment
    }

    [HttpPost("reset")]
    public async Task<IActionResult> Reset()
    {
        if (!await ResetProfile(Tone) || !await ResetProfile(Instructions)) return NotNow();
        _sessionManager.ResetSettings();
        _logger.LogInformation("event=webui_settings_reset");
        return Ok(new { settings = await Read() });
    }

    // ── Themis (via Hub) ───────────────────────────────────────────────

    private static string KeyPath(string key) => $"/api/settings/key/{Uri.EscapeDataString(key)}";

    /// <summary>Profile value (no client/session layer) or the declared default; null = no answer.</summary>
    private async Task<string?> ProfileValue(string key)
    {
        var (status, item) = await _hub.RouteRawAsync("themis", KeyPath(key), HttpMethod.Get, timeoutSeconds: 5);
        if (status < 400 && item.ValueKind == JsonValueKind.Object && item.TryGetProperty("value", out var v))
            return v.ValueKind == JsonValueKind.String ? v.GetString() ?? "" : "";
        _logger.LogWarning("[🔄] event=webui_personal_setting_read_failed key={Key} status={Status}", key, status);
        return null;
    }

    private Task<bool> SetProfile(string key, string value) => Write(key, HttpMethod.Put,
        new Dictionary<string, object?> { ["value"] = value, ["scope"] = "profile", ["actor"] = "webui" }, null);

    /// <summary>Back to the default; nothing saved for it (404) is the same.</summary>
    private Task<bool> ResetProfile(string key) => Write(key, HttpMethod.Delete, null,
        new Dictionary<string, string> { ["scope"] = "profile", ["actor"] = "webui" });

    private async Task<bool> Write(string key, HttpMethod method, object? body, Dictionary<string, string>? query)
    {
        var (status, _) = await _hub.RouteRawAsync("themis", KeyPath(key), method, body, query);
        var ok = status < 400 || (method == HttpMethod.Delete && status == 404);
        if (ok) _logger.LogInformation("event=webui_personal_setting_updated key={Key}", key);
        else _logger.LogWarning("event=webui_personal_setting_write_failed key={Key} status={Status}", key, status);
        return ok;
    }
}

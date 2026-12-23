namespace Hestia.WebUI.Services;

using System.Collections.Concurrent;
using Microsoft.Extensions.Options;
using Hestia.WebUI.Models;

/// <summary>
/// Manages session UUID and per-session settings for the single WebUI user.
/// Mirrors Telegram's session_store.py but in-memory (single-user).
/// </summary>
public class SessionManager
{
    private const string WebUIUserId = "webui_user";
    private readonly ConcurrentDictionary<string, string> _sessions = new();
    private readonly ConcurrentDictionary<string, ConcurrentDictionary<string, string>> _settings = new();
    private readonly ConcurrentDictionary<string, string> _lastMessages = new();
    private readonly ILogger<SessionManager> _logger;
    private readonly string _baseInstructions;

    public SessionManager(IOptions<WebUIOptions> options, ILogger<SessionManager> logger)
    {
        _logger = logger;
        _baseInstructions = options.Value.OracleClientInstructions;
    }

    // ── Session ID ─────────────────────────────────────────────────────

    public string GetOrCreateSession(string userId = WebUIUserId)
    {
        return _sessions.GetOrAdd(userId, _ =>
        {
            var id = Guid.NewGuid().ToString();
            _logger.LogInformation("event=webui_session_created user={User} session={Session}", userId, id);
            return id;
        });
    }

    public string GetSession(string userId = WebUIUserId) => GetOrCreateSession(userId);

    /// <summary>The conversation on screen (one opened again from the history, or the one a message was sent in): the
    /// context gauge, «Compact», the reactions and the page after a reload are about this one.</summary>
    public void SelectSession(string sessionId, string userId = WebUIUserId)
    {
        if (string.IsNullOrWhiteSpace(sessionId) || (_sessions.TryGetValue(userId, out var now) && now == sessionId)) return;
        _sessions[userId] = sessionId;
        _logger.LogInformation("event=webui_session_selected session={Session}", LogText.Line(sessionId));
    }

    /// <summary>A new conversation. The one before stays in the history: only «Delete» deletes it.</summary>
    public string ResetSession(string userId = WebUIUserId)
    {
        _sessions.TryRemove(userId, out var oldSession);
        var newSession = Guid.NewGuid().ToString();
        _sessions[userId] = newSession;

        _logger.LogInformation(
            "event=webui_session_reset user={User} old={Old} new={New}",
            userId, oldSession, newSession);
        return newSession;
    }

    // ── Settings ───────────────────────────────────────────────────────

    public Dictionary<string, string> GetSettings(string userId = WebUIUserId)
    {
        var dict = _settings.GetOrAdd(userId, _ => new ConcurrentDictionary<string, string>());
        return new Dictionary<string, string>(dict);
    }

    public string GetSetting(string key, string userId = WebUIUserId, string defaultValue = "")
    {
        var dict = _settings.GetOrAdd(userId, _ => new ConcurrentDictionary<string, string>());
        return dict.TryGetValue(key, out var value) ? value : defaultValue;
    }

    public void SetSetting(string key, string value, string userId = WebUIUserId)
    {
        var dict = _settings.GetOrAdd(userId, _ => new ConcurrentDictionary<string, string>());
        dict[key] = value;
        _logger.LogInformation("event=webui_setting_updated user={User} key={Key}", userId, key);
    }

    public void UpdateSettings(Dictionary<string, string> settings, string userId = WebUIUserId)
    {
        foreach (var (key, value) in settings)
            SetSetting(key, value, userId);
    }

    public void ResetSettings(string userId = WebUIUserId)
    {
        _settings.TryRemove(userId, out _);
        _logger.LogInformation("event=webui_settings_reset user={User}", userId);
    }

    // ── Last Message ───────────────────────────────────────────────────

    public void SetLastMessage(string message, string userId = WebUIUserId)
        => _lastMessages[userId] = message;

    public string GetLastMessage(string userId = WebUIUserId)
        => _lastMessages.TryGetValue(userId, out var msg) ? msg : "";

    // ── Client Instructions ────────────────────────────────────────────

    public string BuildClientInstructions(string userId = WebUIUserId)
    {
        // Only the WebUI presentation contract: tone and personal instructions are central
        // settings (Themis oracle.chat.*) that Oracle applies itself for client "webui".
        return _baseInstructions;
    }
}

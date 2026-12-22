namespace Hestia.WebUI.Models;

using System.Text.Json;
using System.Text.Json.Serialization;

// ── Auth ────────────────────────────────────────────────────────────────

public record LoginRequest(string Token);

public record LoginResponse(string Status, int ExpiresInSeconds);

public record TelegramLoginRequest(string InitData);

public record TelegramLoginResponse(string Status, string Token, int ExpiresInSeconds);

public record TokenStatusResponse(
    bool Active,
    DateTime? CreatedAt,
    DateTime? ExpiresAt,
    int RemainingSeconds,
    double RemainingHours
);

// ── Session ─────────────────────────────────────────────────────────────

public record SessionInfo(string SessionId);

public record SessionCleared(string Status, string NewSessionId);

// ── Settings ────────────────────────────────────────────────────────────

public record SessionSettings(
    string Tone = "warm",
    string CustomPrompt = "",
    string ThinkingDisplay = "compact"
);

public record SettingsUpdateRequest(
    string? Tone = null,
    string? CustomPrompt = null,
    string? ThinkingDisplay = null
);

// ── Commands ────────────────────────────────────────────────────────────

public record CommandExecuteRequest(
    string Command,
    Dictionary<string, object>? Args = null
);

public record CommandInfo(
    string Command,
    string Title,
    string Description,
    string Method,
    string Path,
    List<string> Clients,
    string ResponseMode,
    string? Group = null
);

// ── Feedback ────────────────────────────────────────────────────────────

public record FeedbackRequest(
    string QualityLabel,
    int? QualityScore = null,
    string FeedbackText = "",
    string? InteractionId = null,
    string? Prompt = null,      // user message the rated answer replied to
    string? Response = null     // rated assistant answer (Metis dataset: instruction/output)
);

public record FeedbackResponse(bool Ok);

// ── Chat (SignalR messages) ─────────────────────────────────────────────

public record ChatHubMessage
{
    [JsonPropertyName("type")]
    public string Type { get; init; } = "";

    /// <summary>«Add now» (type steer): the browser's id of the text, given back when the assistant takes it.</summary>
    [JsonPropertyName("id")]
    public string? Id { get; init; }

    [JsonPropertyName("message")]
    public string? Message { get; init; }

    [JsonPropertyName("session_id")]
    public string? SessionId { get; init; }

    [JsonPropertyName("mode")]
    public string? Mode { get; init; }

    [JsonPropertyName("model")]
    public string? Model { get; init; }

    [JsonPropertyName("question_id")]
    public string? QuestionId { get; init; }

    [JsonPropertyName("answer")]
    public string? Answer { get; init; }

    /// <summary>"Create with the assistant" drawer: page context packet (where the user is, what is selected).
    /// Appended to the client instructions of this turn only.</summary>
    [JsonPropertyName("context")]
    public string? Context { get; init; }

    /// <summary>Who is on screen ({who, places}): Oracle lets the assistant give them orders
    /// (docs/work/2026-12-22-mascot-game).</summary>
    [JsonPropertyName("stage")]
    public JsonElement? Stage { get; init; }

    /// <summary>Live mode «Talk»: the turn was heard and is answered aloud (Oracle keeps it short and speakable,
    /// docs/work/2026-11-06-living-hestia F1).</summary>
    [JsonPropertyName("spoken")]
    public bool? Spoken { get; init; }
}

// ── Oracle NDJSON event (generic) ───────────────────────────────────────

public record OracleEvent(
    [property: JsonPropertyName("type")]
    string Type,
    [property: JsonPropertyName("content")]
    string? Content = null,
    [property: JsonPropertyName("text")]
    string? Text = null,
    [property: JsonPropertyName("action")]
    string? Action = null,
    [property: JsonPropertyName("turn")]
    int? Turn = null,
    [property: JsonPropertyName("tool")]
    string? Tool = null,
    [property: JsonPropertyName("reply")]
    string? Reply = null,
    [property: JsonPropertyName("domain")]
    string? Domain = null,
    [property: JsonPropertyName("session_id")]
    string? SessionId = null,
    [property: JsonPropertyName("event")]
    string? Event = null,
    [property: JsonPropertyName("question_id")]
    string? QuestionId = null,
    [property: JsonPropertyName("header")]
    string? Header = null,
    [property: JsonPropertyName("prompt")]
    string? Prompt = null,
    // object: Oracle options may be strings or {label, value} objects.
    [property: JsonPropertyName("options")]
    object? Options = null,
    [property: JsonPropertyName("data")]
    object? Data = null,
    [property: JsonPropertyName("metadata")]
    object? Metadata = null,
    // Question protocol: free_text | single_choice | multi_choice | confirm
    [property: JsonPropertyName("kind")]
    string? Kind = null,
    [property: JsonPropertyName("required")]
    bool? Required = null,
    [property: JsonPropertyName("timeout_sec")]
    int? TimeoutSec = null,
    // Choice questions that also accept a free answer («Other…», oracle-offline v3 A)
    [property: JsonPropertyName("allow_other")]
    bool? AllowOther = null,
    // needs_input frames (non-interactive callers)
    [property: JsonPropertyName("missing_fields")]
    object? MissingFields = null,
    // notice packets (standard system messages — see Hestia-Shared/hestia-shared.md § Response packets)
    [property: JsonPropertyName("level")]
    string? Level = null,
    [property: JsonPropertyName("icon")]
    string? Icon = null,
    [property: JsonPropertyName("emoji")]
    string? Emoji = null,
    [property: JsonPropertyName("title")]
    string? Title = null,
    [property: JsonPropertyName("detail")]
    string? Detail = null,
    // changes frame: what the answer changed, each with its undo (Cindy 13)
    [property: JsonPropertyName("items")]
    object? Items = null,
    // final: origin of a turn not typed by the owner (Cindy 6)
    [property: JsonPropertyName("origin")]
    object? Origin = null,
    // final: Oracle's id of the turn; a 👍/👎 sends it back (training dataset, docs/work/2026-10-30-training-dataset)
    [property: JsonPropertyName("trace_id")]
    string? TraceId = null,
    // final: the answer is only Hestia's emoji reaction (no text bubble, docs/work/2026-11-06-living-hestia F4)
    [property: JsonPropertyName("reaction_only")]
    bool? ReactionOnly = null,
    // final: the model that answered; the chat marks where it changes inside a conversation
    [property: JsonPropertyName("model")]
    string? Model = null,
    // agent frame: a module agent at work (Oracle operating mode «agents», docs/work/2026-11-06-modules-as-agents)
    [property: JsonPropertyName("agent_id")]
    string? AgentId = null,
    [property: JsonPropertyName("module")]
    string? Module = null,
    [property: JsonPropertyName("label")]
    string? Label = null,
    [property: JsonPropertyName("task")]
    string? Task = null,
    [property: JsonPropertyName("summary")]
    string? Summary = null,
    [property: JsonPropertyName("ok")]
    bool? Ok = null,
    [property: JsonPropertyName("ms")]
    int? Ms = null,
    // final: «agents» when the turn ran in that operating mode
    [property: JsonPropertyName("operating_mode")]
    string? OperatingMode = null
);

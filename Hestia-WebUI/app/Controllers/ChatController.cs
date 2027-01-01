namespace Hestia.WebUI.Controllers;

using System.Text.Json;
using Microsoft.AspNetCore.Mvc;
using Hestia.WebUI.Models;
using Hestia.WebUI.Services;

/// <summary>
/// REST-based document upload endpoint for file analysis, plus the chat header's context gauge
/// (window use + this conversation's consumption, from Oracle via the Hub) and "Compact".
/// For text chat, use SignalR ChatHub (/hubs/chat).
/// </summary>
[ApiController]
[Route("api/webui/chat")]
public class ChatController : ControllerBase
{
    private readonly OracleStreamService _oracleStream;
    private readonly SessionManager _sessionManager;
    private readonly HubClient _hub;
    private readonly ILogger<ChatController> _logger;

    public ChatController(OracleStreamService oracleStream, SessionManager sessionManager, HubClient hub,
        ILogger<ChatController> logger)
    {
        _oracleStream = oracleStream;
        _sessionManager = sessionManager;
        _hub = hub;
        _logger = logger;
    }

    /// <summary>Context window use of the current conversation + provider in use + its consumption.</summary>
    [HttpGet("context")]
    public async Task<IActionResult> Context()
    {
        var (status, payload) = await _hub.RouteRawAsync("oracle", "/api/chat/context", HttpMethod.Get,
            query: new Dictionary<string, string> { ["session_id"] = _sessionManager.GetSession(), ["client"] = "webui" }, timeoutSeconds: 15);
        return StatusCode(status, payload);
    }

    /// <summary>The button "model and level": who answers now, the models already set up and the levels each one has,
    /// with what was picked for the conversation (the current one, or the one of a page: <c>session_id</c>).</summary>
    [HttpGet("models")]
    public async Task<IActionResult> Models([FromQuery(Name = "session_id")] string? sessionId = null)
    {
        var (status, payload) = await _hub.RouteRawAsync("oracle", "/api/chat/models", HttpMethod.Get,
            query: new Dictionary<string, string> { ["session_id"] = string.IsNullOrWhiteSpace(sessionId) ? _sessionManager.GetSession() : sessionId, ["client"] = "webui" }, timeoutSeconds: 40);
        return StatusCode(status, payload);
    }

    /// <summary>A dictated message put in order with the current conversation beside it.</summary>
    [HttpPost("dictation")]
    public async Task<IActionResult> Dictation([FromBody] JsonElement body)
    {
        string Field(string name) => body.ValueKind == JsonValueKind.Object && body.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString() ?? "" : "";
        var (text, sid) = (Field("text"), Field("session_id"));
        var (status, payload) = await _hub.RouteRawAsync("oracle", "/api/chat/dictation", HttpMethod.Post,
            new { text, session_id = string.IsNullOrWhiteSpace(sid) ? _sessionManager.GetSession() : sid }, timeoutSeconds: 25);
        return StatusCode(status, payload);
    }

    /// <summary>What is still waiting in the current conversation, so a reloaded page draws it again
    /// (oracle-offline v3 A + G): the assistant's open questions and the messages still in the queue.</summary>
    [HttpGet("pending")]
    public async Task<IActionResult> Pending()
    {
        var sid = _sessionManager.GetSession();
        var (qStatus, qPayload) = await _hub.RouteRawAsync("oracle", "/api/chat/questions", HttpMethod.Get,
            query: new Dictionary<string, string> { ["session_id"] = sid }, timeoutSeconds: 8);
        var questions = qStatus < 400 && qPayload.ValueKind == JsonValueKind.Object
                        && qPayload.TryGetProperty("questions", out var q) ? q.Clone() : JsonDocument.Parse("[]").RootElement;
        var queued = new List<object>();
        foreach (var state in new[] { "queued", "answering" })
        {
            var (status, payload) = await _hub.RouteRawAsync("archive", "/api/chat-queue", HttpMethod.Get,
                query: new Dictionary<string, string> { ["client"] = ChatQueueService.Client, ["state"] = state },
                timeoutSeconds: 8);
            if (status >= 400 || !payload.TryGetProperty("items", out var items)) continue;
            foreach (var item in items.EnumerateArray())
                if (item.GetProperty("session_id").GetString() == sid)
                    queued.Add(new
                    {
                        queue_id = item.GetProperty("id").GetInt32(),
                        text = item.GetProperty("text").GetString() ?? "",
                        created_at = item.TryGetProperty("created_at", out var c) ? c.GetString() : null,
                    });
        }
        return Ok(new { session_id = sid, questions, queued });
    }

    public record ReactionBody(string? Emoji, string? Text);

    /// <summary>The owner reacted with an emoji to one of Hestia's messages (docs/work/2026-11-06-living-hestia F4):
    /// Oracle keeps one history line so the next turn knows it. Empty emoji = reaction taken away.</summary>
    [HttpPost("reaction")]
    public async Task<IActionResult> Reaction([FromBody] ReactionBody body)
    {
        var sid = _sessionManager.GetSession();
        var emoji = (body.Emoji ?? "").Trim();
        if (emoji.Length > 16) emoji = emoji[..16];
        var text = (body.Text ?? "").Trim();
        if (text.Length > 300) text = text[..300];
        var (status, payload) = await _hub.RouteRawAsync("oracle", "/api/chat/reaction", HttpMethod.Post,
            body: new { session_id = sid, emoji, text }, timeoutSeconds: 10);
        _logger.LogInformation("event=webui_chat_reaction session={S} status={St}", sid, status);
        return StatusCode(status, payload);
    }

    /// <summary>Summarise older messages of the current conversation (frees context).</summary>
    [HttpPost("compact")]
    public async Task<IActionResult> Compact()
    {
        var sid = _sessionManager.GetSession();
        _logger.LogInformation("event=webui_chat_compact session={S}", sid);
        var (status, payload) = await _hub.RouteRawAsync("oracle", "/api/chat/compact", HttpMethod.Post,
            query: new Dictionary<string, string> { ["session_id"] = sid }, timeoutSeconds: 120);
        return StatusCode(status, payload);
    }

    [HttpPost("document")]
    [RequestSizeLimit(52_428_800)] // 50 MB
    public async Task<IActionResult> UploadDocument(
        IFormFile file,
        [FromForm] string message = "",
        [FromForm] string? sessionId = null,
        [FromForm] string? context = null)
    {
        if (file is null || file.Length == 0)
            return BadRequest(new { detail = "No file provided" });

        var mimeType = (file.ContentType ?? "application/octet-stream")
            .Split(';')[0].Trim().ToLowerInvariant();

        if (!Readable(mimeType)) mimeType = MimeByName(file.FileName) ?? mimeType;


        if (!Readable(mimeType))
            return BadRequest(new { detail = Texts.Tr("I can't read this kind of file.") });

        var sid = string.IsNullOrWhiteSpace(sessionId)
            ? _sessionManager.GetOrCreateSession()
            : sessionId;

        _logger.LogInformation("event=webui_document_upload file={File} mime={Mime} size={Size}",
            file.FileName, mimeType, file.Length);

        using var ms = new MemoryStream();
        await file.CopyToAsync(ms);
        var bytes = ms.ToArray();

        var clientInstructions = _sessionManager.BuildClientInstructions();
        if (!string.IsNullOrWhiteSpace(context))
            clientInstructions += "\nSent from a page. Page context: " + (context.Length > 2000 ? context[..2000] : context);

        Response.ContentType = "application/x-ndjson";
        Response.Headers["Cache-Control"] = "no-cache";
        Response.Headers["X-Content-Type-Options"] = "nosniff";

        await foreach (var raw in _oracleStream.StreamDocumentAsync(
            bytes, file.FileName ?? "document", mimeType,
            message, sid, clientInstructions))
        {
            var evt = raw.Type == OracleStreamService.UnavailableType
                ? new OracleEvent("error", Content: Texts.Tr("I cannot answer: the part of me that thinks is starting, or it stopped."))
                : raw;
            var json = JsonSerializer.Serialize(evt,
                new JsonSerializerOptions { PropertyNamingPolicy = JsonNamingPolicy.CamelCase });
            await Response.WriteAsync(json + "\n");
            await Response.Body.FlushAsync();
        }

        return new EmptyResult();
    }

    /// <summary>What the assistant can read (<c>hestia_common.file_kinds.readable</c>, which decides again in Oracle).</summary>
    public static bool Readable(string mime) => mime.StartsWith("image/") || mime.StartsWith("audio/")
        || mime.StartsWith("video/") || mime.StartsWith("text/") || OracleStreamService.AcceptedMimes.Contains(mime);

    /// <summary>The type from the file name, when the browser does not know it (notes, code, photos of a phone).</summary>
    public static string? MimeByName(string? name) => Path.GetExtension(name ?? "").ToLowerInvariant() switch
    {
        ".md" or ".markdown" => "text/markdown",
        ".yml" or ".yaml" => "application/yaml",
        ".csv" => "text/csv",
        ".txt" or ".log" or ".ini" or ".cfg" or ".conf" or ".toml" or ".sql" or ".py" or ".js" or ".ts" or ".tsx" or ".jsx"
            or ".css" or ".scss" or ".cs" or ".java" or ".c" or ".h" or ".cpp" or ".go" or ".rs" or ".sh" or ".bat" or ".ps1"
            or ".rb" or ".php" or ".kt" or ".swift" or ".tex" or ".srt" or ".vtt" or ".ics" or ".vcf" or ".eml" => "text/plain",
        ".tsv" => "text/tab-separated-values",
        ".pdf" => "application/pdf",
        ".docx" => "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".xlsx" => "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".pptx" => "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        ".json" => "application/json",
        ".xml" => "application/xml",
        ".heic" => "image/heic",
        ".heif" => "image/heif",
        ".opus" or ".oga" => "audio/ogg",
        ".flac" => "audio/flac",
        ".m4a" => "audio/m4a",
        _ => null,
    };

    public record QuickAsk(string? Message, string? SessionId);

    /// <summary>
    /// «Ask on the fly» from the search box (Tab or a leading «?», docs/work/2026-11-27-webui-rethink piece 3): one
    /// short answer in the browser's «Quick questions» conversation, Quick mode (fast models, the chat's tools).
    /// NDJSON like the chat (<c>token</c>, <c>final</c>, <c>error</c>); the conversation is saved like any other, so
    /// «Continue in chat» opens it.
    /// </summary>
    [HttpPost("quick")]
    public async Task<IActionResult> Quick([FromBody] QuickAsk req)
    {
        var message = req.Message?.Trim() ?? "";
        if (message.Length == 0) return BadRequest(new { detail = "empty message" });
        if (message.Length > 2000) message = message[..2000];
        // A conversation id is letters, digits, «-» and «_» (the browser makes it): anything else starts a new one.
        var asked = req.SessionId?.Trim() ?? "";
        var sid = asked.Length is > 0 and <= 64 && asked.All(c => char.IsAsciiLetterOrDigit(c) || c is '-' or '_')
            ? asked.Replace("\r", "").Replace("\n", "")
            : Guid.NewGuid().ToString("N");
        var instructions = _sessionManager.BuildClientInstructions() +
            "\nQuick question from the search box: answer in one to three short sentences, no lists or headings." +
            " Use a tool only if the answer needs one.";
        _logger.LogInformation("event=quick_ask_start session={S} msg_len={L}", sid, message.Length);

        Response.ContentType = "application/x-ndjson";
        Response.Headers["Cache-Control"] = "no-cache";
        Response.Headers["X-Content-Type-Options"] = "nosniff";
        await foreach (var evt in _oracleStream.StreamChatAsync(message, sid, "quick", "generic", instructions,
            HttpContext.RequestAborted))
        {
            var frame = evt.Type == OracleStreamService.UnavailableType
                ? new OracleEvent("error", Content: Texts.Tr("I cannot answer: the part of me that thinks is starting, or it stopped."))
                : evt;
            await Response.WriteAsync(JsonSerializer.Serialize(frame) + "\n");
            await Response.Body.FlushAsync();
            if (frame.Type == "error") break;
        }
        return new EmptyResult();
    }
}

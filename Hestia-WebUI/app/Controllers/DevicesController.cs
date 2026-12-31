namespace Hestia.WebUI.Controllers;

using System.Text.Json;
using Microsoft.AspNetCore.Mvc;
using Hestia.WebUI.Services;

/// <summary>
/// Recognised devices: a new one asks (open, few at a time), a recognised one approves. The authenticator's code is
/// needed for a device asking from outside, for whoever approves from Telegram, and to let a blocked one in again;
/// blocking never needs it. Dossier docs/work/2026-12-24-app-on-phone-and-tablet §3.4.
/// </summary>
[ApiController]
[Route("api/webui/devices")]
public class DevicesController : ControllerBase
{
    private readonly DeviceRegistry _devices;
    private readonly DeviceAccess _access;
    private readonly TokenManager _tokens;
    private readonly HubClient _hub;
    private readonly ILogger<DevicesController> _logger;

    public DevicesController(DeviceRegistry devices, DeviceAccess access, TokenManager tokens, HubClient hub, ILogger<DevicesController> logger)
    { _devices = devices; _access = access; _tokens = tokens; _hub = hub; _logger = logger; }

    public record AskBody(string? Name, string? Kind, string? Client, string? Key, string? Was);
    public record ClaimBody(string? Claim, string? Code);
    public record CodeBody(string? Code);
    public record ApproveBody(string? Code, string? Same);
    public record JoinBody(string? With);
    public record BackBody(bool Forget);
    public record NameBody(string? Name, string? Kind);
    public record LostBody(bool Telegram, bool Tunnel, bool Others);

    private Entry Who => HttpContext.Items[DeviceAccess.Item] as Entry ?? new Entry("");
    private IActionResult Wrong(string text, int status = 400) => StatusCode(status, new { detail = text });
    private IActionResult BadCode() => Wrong(Texts.Tr("The code is not right, or it was already used"), 403);

    // ── Open to who is not recognised yet (TokenAuthMiddleware) ────────────
    [HttpPost("ask")]
    public IActionResult Ask([FromBody] AskBody body)
    {
        var home = _access.AtHome(HttpContext);
        var asked = _devices.Ask(body.Name ?? "", body.Kind ?? "", body.Client ?? "", body.Key ?? "", home, body.Was ?? "");
        if (asked is null) return Wrong(Texts.Tr("Too many devices are waiting: try again in ten minutes"), 429);
        _ = NotifyAsync(body.Name ?? "", asked.Number, home);
        return Ok(new { request_id = asked.RequestId, claim = asked.Claim, number = asked.Number, expires_in = asked.ExpiresInSeconds,
            codes = !home || _devices.HasAuthenticator });      // away it is not said whether there is one
    }

    /// <summary>The waiting device looks at its own request, or enters by itself with a recovery code.</summary>
    [HttpPost("ask/{id}")]
    public IActionResult Answer(string id, [FromBody] ClaimBody body)
    {
        if (!string.IsNullOrEmpty(body.Code))
        {
            if (_devices.Find(id) is not { } r) return Wrong(Texts.Tr("The request has expired: ask again"), 404);
            if (!_devices.CheckCode(body.Code)) return Wrong(Texts.Tr("The code is not right, or it was already used"), 403);
            _devices.Approve(id, r.Was);
        }
        if (_devices.Answer(id, body.Claim ?? "") is not { } a) return Wrong(Texts.Tr("The request has expired: ask again"), 404);
        _access.Remember(HttpContext, a.Token);
        return Ok(new { status = a.Status, device_id = a.Device, token = a.Token });
    }

    /// <summary>A recognised browser whose pages lost the secret takes it back from its cookie. Only for this site's own
    /// pages: the cookie is never sent from another site, and another page of the same computer cannot read the answer.</summary>
    [HttpPost("back")]
    public IActionResult Back([FromBody] BackBody body)
    {
        if (!Uri.TryCreate(Request.Headers.Origin.FirstOrDefault(), UriKind.Absolute, out var page) || page.Authority != Request.Host.Value)
            return Wrong(Texts.Tr("Not allowed"), 403);
        if (body.Forget) { DeviceAccess.Forget(HttpContext); return Ok(new { status = "ok", device_id = "", token = "" }); }
        var token = Request.Cookies[DeviceAccess.Cookie] ?? "";
        return token.StartsWith("d.") && _devices.FromToken(token, _access.AtHome(HttpContext)) is { } device
            ? Ok(new { status = "ok", device_id = device, token })
            : Ok(new { status = "unknown", device_id = "", token = "" });
    }

    private async Task NotifyAsync(string name, string number, bool home)
    {
        var who = System.Net.WebUtility.HtmlEncode(name.Length > 60 ? name[..60] : name);
        var body = new
        {
            event_type = "service.action_required", domain = "system", entity_id = "webui.device_request",
            payload = new Dictionary<string, object?>
            {
                ["kind"] = "webui.device_request", ["service"] = "webui", ["source"] = "webui", ["domain"] = "system",
                ["_source"] = "webui", ["_title"] = Texts.Tr("A new device asks to enter"), ["target"] = "owner",
                ["replaces"] = "webui.device_request", ["level"] = "warning", ["_actions"] = Array.Empty<object>(),
                ["_link"] = new { module = "webui", page = "devices" },
                ["_message"] = home
                    ? Texts.Tr("{0}, at home. It shows the number {1}. Approve it in Devices only if it is yours.", who, number)
                    : Texts.Tr("{0}, from outside home. It shows the number {1}. Approve it in Devices only if it is yours.", who, number),
            },
        };
        try { await _hub.RouteRawAsync("hermes", "/api/events/ingest", HttpMethod.Post, body, timeoutSeconds: 8); }
        catch (Exception e) { _logger.LogWarning("[🔄] event=device_request_not_notified error={Error}", e.Message); }
    }

    // ── For who is in ──────────────────────────────────────────────────────
    [HttpGet]
    public IActionResult List() => Ok(new
    {
        me = Who.Device, how = Who.How, closed = _devices.Closed, authenticator = _devices.HasAuthenticator,
        recovery_left = _devices.RecoveryLeft, telegram_stopped = _devices.TelegramStopped,
        devices = _devices.Devices.Select(d => new
        {
            id = d.Id, name = d.Name, kind = d.Kind, client = d.Client, app = d.Key.Length > 0, blocked = d.Blocked, created_at = d.CreatedAt,
            visits = d.Visits.Select(v => new { at = v.At, until = v.Until, home = v.Home }),
        }),
        waiting = _devices.Pending.Select(r => new { id = r.Id, name = r.Name, kind = r.Kind, client = r.Client, number = r.Number, home = r.Home, needs_code = _devices.HasAuthenticator && NeedsCode(r.Home),
            was = r.Was, can_be = _devices.CanBe(r).Select(d => new { id = d.Id, name = d.Name, blocked = d.Blocked }) }),
    });

    /// <summary>The first device: from here on the home network alone does not open anymore.</summary>
    [HttpPost("first")]
    public IActionResult First([FromBody] NameBody body) =>
        Who.How is "home" or "code" && _devices.First(body.Name ?? "", body.Kind ?? "") is { } made
            ? Known(made.Device, made.Token)
            : Wrong(Texts.Tr("There is already a recognised device: approve this one from there"), 409);

    private IActionResult Known(string device, string token) { _access.Remember(HttpContext, token); return Ok(new { device_id = device, token }); }

    /// <summary>No code while the house is still open to whoever is at home: it would stop nobody.</summary>
    private bool NeedsCode(bool home) => !home || Who.Device.Length == 0 && _devices.Closed;

    /// <summary>The code is asked only when an authenticator is linked. Without one a recognised device decides alone (it
    /// sees the number); a session opened inside Telegram cannot: whoever holds the phone would let himself in.</summary>
    private IActionResult? Stopped(bool needsCode, string? code) => !_devices.HasAuthenticator
        ? Who.Device.Length > 0 || !_devices.Closed ? null : Wrong(Texts.Tr("Do it from a recognised device"), 409)
        : needsCode && !_devices.CheckCode(code) ? BadCode() : null;

    [HttpPost("waiting/{id}/approve")]
    public IActionResult Approve(string id, [FromBody] ApproveBody body)
    {
        if (_devices.Find(id) is not { } r) return Wrong(Texts.Tr("The request has expired: ask again"), 404);
        var same = _devices.CanBe(r).FirstOrDefault(d => d.Id == body.Same);
        if (!string.IsNullOrEmpty(body.Same) && same is null) return Done(false);
        if (Stopped(NeedsCode(r.Home) || same is { Blocked: true }, body.Code) is { } no) return no;
        return _devices.Approve(id, same?.Id ?? "") ? Ok(new { status = "ok" }) : Wrong(Texts.Tr("The request has expired: ask again"), 404);
    }

    [HttpPost("waiting/{id}/refuse")]
    public IActionResult Refuse(string id) => _devices.Refuse(id) ? Ok(new { status = "ok" }) : Wrong(Texts.Tr("The request has expired: ask again"), 404);

    [HttpPut("{id}")]
    public IActionResult Rename(string id, [FromBody] NameBody body) => Done(!string.IsNullOrWhiteSpace(body.Name) && _devices.Rename(id, body.Name));

    /// <summary>Lost or stolen: blocked at once; Telegram's commands and the way from outside stop too, when asked.</summary>
    [HttpPost("{id}/block")]
    public async Task<IActionResult> Block(string id, [FromBody] LostBody body)
    {
        if (body.Others)
        {
            if (Who.Device.Length == 0) return Wrong(Texts.Tr("Do it from a recognised device"), 409);
            _devices.BlockAllBut(Who.Device);
        }
        else if (!_devices.SetBlocked(id, true)) return Done(false);
        var telegram = !body.Telegram || await TelegramAsync(true);
        var tunnel = !body.Tunnel || (await _hub.RouteRawAsync("hephaestus", "/api/setup/tunnel", HttpMethod.Post, new { on = false }, timeoutSeconds: 30)).Status < 400;
        _logger.LogWarning("event=device_blocked others={Others} telegram={Telegram} tunnel={Tunnel}", body.Others, telegram, tunnel);
        return Ok(new { status = "ok", telegram, tunnel });      // false = asked and not done: the page says it
    }

    [HttpPost("{id}/unblock")]
    public IActionResult Unblock(string id, [FromBody] CodeBody body) => Stopped(true, body.Code) ?? Done(_devices.SetBlocked(id, false));

    /// <summary>Two lines are the same computer or phone: they become one.</summary>
    [HttpPost("{id}/join")]
    public IActionResult Join(string id, [FromBody] JoinBody body) => Who.Device.Length == 0
        ? Wrong(Texts.Tr("Do it from a recognised device"), 409) : Done(_devices.Join(id, body.With ?? ""));

    [HttpDelete("{id}")]
    public IActionResult Remove(string id) => Done(_devices.Remove(id));

    [HttpPost("telegram/resume")]
    public async Task<IActionResult> ResumeTelegram([FromBody] CodeBody body) =>
        Stopped(true, body.Code) is { } no ? no : await TelegramAsync(false) ? Ok(new { status = "ok" }) : Wrong(Texts.Tr("Telegram does not answer: try again"), 503);

    private async Task<bool> TelegramAsync(bool stop)
    {
        // Here first when stopping: the Mini App closes even if the bot does not answer.
        if (stop) { _devices.StopTelegram(true); _tokens.EndMiniApps(); }
        var (status, _) = await _hub.RouteRawAsync("telegram", "/api/access", HttpMethod.Post, new { stopped = stop }, timeoutSeconds: 10);
        if (!stop && status < 400) _devices.StopTelegram(false);
        return status < 400;
    }

    /// <summary>A minute-long, one-use way in for the chat's WebSocket, that cannot carry a signature.</summary>
    [HttpPost("ticket")]
    public IActionResult Ticket() => Who.Device.Length > 0 ? Ok(new { ticket = _devices.Ticket(Who.Device) }) : Wrong(Texts.Tr("Do it from a recognised device"), 409);

    // ── Authenticator app ──────────────────────────────────────────────────
    /// <summary>A new secret for the authenticator app; the old one keeps working until the new one is confirmed.</summary>
    [HttpPost("authenticator")]
    public IActionResult NewAuthenticator([FromBody] CodeBody body)
    {
        if (Who.How == "telegram") return Wrong(Texts.Tr("Do it from a recognised device"), 409);
        if (_devices.HasAuthenticator && !_devices.CheckCode(body.Code)) return BadCode();
        var secret = _devices.NewAuthenticator();
        return Ok(new { secret, uri = $"otpauth://totp/Hestia?secret={secret}&issuer=Hestia" });
    }

    [HttpPost("authenticator/confirm")]
    public IActionResult ConfirmAuthenticator([FromBody] CodeBody body) =>
        Who.How != "telegram" && _devices.ConfirmAuthenticator(body.Code ?? "") is { } codes ? Ok(new { recovery = codes }) : Wrong(Texts.Tr("The code is not right, or it was already used"), 403);

    private IActionResult Done(bool ok) => ok ? Ok(new { status = "ok" }) : Wrong(Texts.Tr("This device is no longer in the list"), 404);
}

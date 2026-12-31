namespace Hestia.WebUI.Controllers;

using System.Text.Json;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.SignalR;
using Hestia.WebUI.Hubs;
using Hestia.WebUI.Services;

/// <summary>
/// Recognised devices, asked like Google does: a new one shows a number (open, few at a time), the owner says yes on a
/// recognised one or taps that number on Telegram. With an authenticator linked, from outside home the new device then
/// writes its code, once; the code is needed also to let a blocked one in again, never to block. Dossier docs/work/2026-12-24-app-on-phone-and-tablet §3.4.
/// </summary>
[ApiController]
[Route("api/webui/devices")]
public class DevicesController : ControllerBase
{
    private readonly DeviceRegistry _devices;
    private readonly DeviceAccess _access;
    private readonly TokenManager _tokens;
    private readonly HubClient _hub;
    private readonly OpenPages _pages;
    private readonly WayFromOutside _way;
    private readonly IHubContext<ChatHub> _browsers;
    private readonly ILogger<DevicesController> _logger;

    public DevicesController(DeviceRegistry devices, DeviceAccess access, TokenManager tokens, HubClient hub, OpenPages pages, WayFromOutside way,
        IHubContext<ChatHub> browsers, ILogger<DevicesController> logger)
    { _devices = devices; _access = access; _tokens = tokens; _hub = hub; _pages = pages; _way = way; _browsers = browsers; _logger = logger; }

    public record AskBody(string? Name, string? Kind, string? Client, string? Key, string? Was);
    public record ClaimBody(string? Claim, string? Code);
    public record CodeBody(string? Code);
    public record ApproveBody(string? Same);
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
        _ = TellPagesAsync();
        if (_devices.Find(asked.RequestId) is { } r && MayNotify(home)) _ = NotifyAsync(r);
        return Ok(new { request_id = asked.RequestId, claim = asked.Claim, number = asked.Number, expires_in = asked.ExpiresInSeconds,
            codes = !home || _devices.HasAuthenticator });      // away it is not said whether there is one
    }

    /// <summary>The waiting device looks at its own request, or enters by itself with a recovery code.</summary>
    [HttpPost("ask/{id}")]
    public IActionResult Answer(string id, [FromBody] ClaimBody body)
    {
        if (!string.IsNullOrEmpty(body.Code))
        {
            if (_devices.Find(id) is null) return Wrong(Texts.Tr("The request has expired: ask again"), 404);
            if (!_devices.Prove(id, body.Code, _access.AtHome(HttpContext))) return BadCode();
            _ = TellPagesAsync();
        }
        if (_devices.Answer(id, body.Claim ?? "") is not { } a) return Wrong(Texts.Tr("The request has expired: ask again"), 404);
        _access.Remember(HttpContext, a.Token);
        if (a.Status == "approved") _ = EnteredAsync(a.Device, _access.AtHome(HttpContext));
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

    /// <summary>Every open page reads the requests again: the window opens, or closes where another one answered.</summary>
    private Task TellPagesAsync() => _browsers.Clients.All.SendAsync("ReceiveDevices");

    private static readonly Queue<DateTime> _toldOutside = new();
    /// <summary>Who only knows the address must not be able to fill Telegram with questions: from outside home six notices
    /// an hour. The other requests are still on the open pages and in «Devices and access».</summary>
    private static bool MayNotify(bool home)
    {
        if (home) return true;
        lock (_toldOutside)
        {
            while (_toldOutside.TryPeek(out var t) && t < DateTime.UtcNow.AddHours(-1)) _toldOutside.Dequeue();
            if (_toldOutside.Count >= 6) return false;
            _toldOutside.Enqueue(DateTime.UtcNow);
            return true;
        }
    }

    private const string RequestKey = "webui.device_request";
    private static string Html(string text) => System.Net.WebUtility.HtmlEncode(text);

    /// <summary>Like Google's prompt: the new device shows a number, the notice (Telegram, the inbox) offers three. Who only
    /// taps to make it go away has two chances in three of closing the door.</summary>
    private Task NotifyAsync(DeviceRegistry.Request r) => SendAsync($"{RequestKey}.{r.Id}", "service.action_required", new()
    {
        ["_title"] = Texts.Tr("A new device asks to enter"), ["replaces"] = $"{RequestKey}.{r.Id}", ["_level"] = "warning",
        ["_link"] = new { module = "webui", page = "devices" },
        ["_actions"] = r.Numbers.Select(n => Answer(n, n, "default", r, n)).Append(Answer("no", Texts.Tr("It is not me"), "danger", r, "")).ToArray(),
        ["_message"] = r.Home ? Texts.Tr("{0}, at home. If it is yours, tap the number you see on it.", Html(r.Name))
            : Texts.Tr("{0}, from outside home. If it is yours, tap the number you see on it.", Html(r.Name)),
    });
    private static object Answer(string id, string label, string style, DeviceRegistry.Request r, string number) => new
    {
        id, label, style, service = "webui", method = "POST", path = $"/api/devices/answer/{r.Id}", body = new { word = r.Word, number }, resolves = true,
    };

    /// <summary>Answered from a page: the same question leaves Telegram.</summary>
    private Task CloseNoticeAsync(string request, string outcome) => SendAsync($"{RequestKey}.{request}.closed", "service.action_required",
        new() { ["closes"] = $"{RequestKey}.{request}", ["decision"] = "resolved", ["outcome_text"] = outcome });

    /// <summary>Every entry of a new device is said, with the way to undo it.</summary>
    private Task EnteredAsync(string device, bool home)
    {
        var d = _devices.Devices.FirstOrDefault(x => x.Id == device);
        return d is null ? Task.CompletedTask : SendAsync("webui.device_entered." + device, "service.action_required", new()
        {
            ["_title"] = Texts.Tr("A device entered"), ["_level"] = "info", ["_optional"] = true, ["_link"] = new { module = "webui", page = "devices" },
            ["_message"] = home ? Texts.Tr("{0}, at home. From now on it enters by itself. If it was not you, block it.", Html(d.Name))
                : Texts.Tr("{0}, from outside home. From now on it enters by itself. If it was not you, block it.", Html(d.Name)),
            ["_actions"] = new[] { new { id = "block", label = Texts.Tr("Block it"), style = "danger", service = "webui", method = "POST", path = $"/api/devices/block/{device}", body = new { }, resolves = true } },
        });
    }

    private async Task SendAsync(string id, string type, Dictionary<string, object?> payload)
    {
        payload["kind"] = id.StartsWith(RequestKey) ? RequestKey : "webui.device_entered";
        payload["service"] = payload["source"] = payload["_source"] = "webui";
        payload["domain"] = "system";
        payload["target"] = "owner";
        payload["_urgent"] = true;      // whoever waits is in front of the screen, whichever client he used last
        try { await _hub.RouteRawAsync("hermes", "/api/events/ingest", HttpMethod.Post, new { event_type = type, domain = "system", entity_id = id, payload }, timeoutSeconds: 8); }
        catch (Exception e) { _logger.LogWarning("[🔄] event=device_notice_not_sent error={Error}", e.Message); }
    }

    // ── The buttons of the notices (Hermes, through the Hub: Hestia's own containers only) ──
    public record TapBody(string? Word, string? Number);

    /// <summary>The right number lets it in, the wrong one or «it is not me» closes the request. From outside home, with an
    /// authenticator linked, the new device then asks its code.</summary>
    [HttpPost("/api/devices/answer/{id}")]
    [InternalNetworkGuard]
    public async Task<IActionResult> Tapped(string id, [FromBody] TapBody body)
    {
        if (_devices.Find(id) is not { Status: "pending" } r || r.Word != body.Word)
            return StatusCode(409, new { message = Texts.Tr("The request has expired: ask again") });
        if (body.Number != r.Number)
        {
            _devices.Refuse(id);
            await TellPagesAsync();
            return Ok(new { message = string.IsNullOrEmpty(body.Number) ? Texts.Tr("Refused.") : Texts.Tr("Wrong number: refused. Ask again from the device.") });
        }
        // From a chat nobody can say which one it is: the one it says it was, if it is still allowed in.
        var same = _devices.CanBe(r).FirstOrDefault(d => d.Id == r.Was && !d.Blocked)?.Id ?? "";
        var code = _devices.HasAuthenticator;
        _devices.Approve(id, same, code);
        _logger.LogInformation("event=device_approved by=notice code={Code}", code);
        await TellPagesAsync();
        return Ok(new { message = code ? Texts.Tr("Now write on it the code of your authenticator app.") : Texts.Tr("Approved: it can enter.") });
    }

    [HttpPost("/api/devices/block/{id}")]
    [InternalNetworkGuard]
    public IActionResult BlockFromNotice(string id)
    {
        if (!_devices.SetBlocked(id, true)) return StatusCode(409, new { message = Texts.Tr("This device is no longer in the list") });
        ClosePages();
        return Ok(new { message = Texts.Tr("Blocked.") });
    }

    // ── For who is in ──────────────────────────────────────────────────────
    [HttpGet]
    public async Task<IActionResult> List() => Ok(new
    {
        me = Who.Device, how = Who.How, closed = _devices.Closed, authenticator = _devices.HasAuthenticator,
        recovery_left = _devices.RecoveryLeft, telegram_stopped = _devices.TelegramStopped,
        bot = await _way.BotAsync(), app_url = DeviceAccess.AppUrl,
        devices = _devices.Devices.Select(d => new
        {
            id = d.Id, name = d.Name, kind = d.Kind, client = d.Client, app = d.Key.Length > 0, online = !d.Blocked && d.Names.Append(d.Id).Any(_pages.Has), blocked = d.Blocked, created_at = d.CreatedAt,
            visits = d.Visits.Select(v => new { at = v.At, until = v.Until, home = v.Home }),
        }),
        waiting = _devices.Pending.Select(r => new { id = r.Id, name = r.Name, kind = r.Kind, client = r.Client, number = r.Number, home = r.Home, needs_code = NeedsCode(r.Home),
            was = r.Was, can_be = _devices.CanBe(r).Select(d => new { id = d.Id, name = d.Name, blocked = d.Blocked }) }),
    });

    /// <summary>The first device: from here on the home network alone does not open anymore.</summary>
    [HttpPost("first")]
    public IActionResult First([FromBody] NameBody body) =>
        Who.How is "home" or "code" && _devices.First(body.Name ?? "", body.Kind ?? "") is { } made
            ? Known(made.Device, made.Token)
            : Wrong(Texts.Tr("There is already a recognised device: approve this one from there"), 409);

    private IActionResult Known(string device, string token) { _access.Remember(HttpContext, token); return Ok(new { device_id = device, token }); }

    /// <summary>With an authenticator linked, the second step: the new device writes its code, once. At home a yes given on a
    /// recognised device is enough; a page inside Telegram is not one.</summary>
    private bool NeedsCode(bool home) => _devices.HasAuthenticator && (!home || Who.Device.Length == 0 && _devices.Closed);

    /// <summary>To open again what was blocked for good reason: the authenticator's code when one is linked, else a
    /// recognised device. Not a session inside Telegram: whoever holds the lost phone would undo the block.</summary>
    private IActionResult? Stopped(string? code) => !_devices.HasAuthenticator
        ? Who.Device.Length > 0 || !_devices.Closed ? null : Wrong(Texts.Tr("Do it from a recognised device"), 409)
        : !_devices.CheckCode(code) ? BadCode() : null;

    [HttpPost("waiting/{id}/approve")]
    public IActionResult Approve(string id, [FromBody] ApproveBody body)
    {
        if (_devices.Find(id) is not { } r) return Wrong(Texts.Tr("The request has expired: ask again"), 404);
        var same = _devices.CanBe(r).FirstOrDefault(d => d.Id == body.Same);
        if (!string.IsNullOrEmpty(body.Same) && same is null) return Done(false);
        if (same is { Blocked: true } && !_devices.HasAuthenticator && Who.Device.Length == 0) return Wrong(Texts.Tr("Do it from a recognised device"), 409);
        if (!_devices.Approve(id, same?.Id ?? "", NeedsCode(r.Home) || _devices.HasAuthenticator && same is { Blocked: true })) return Wrong(Texts.Tr("The request has expired: ask again"), 404);
        _ = CloseNoticeAsync(id, Texts.Tr("Approved: it can enter."));
        _ = TellPagesAsync();
        return Ok(new { status = "ok" });
    }

    [HttpPost("waiting/{id}/refuse")]
    public IActionResult Refuse(string id)
    {
        if (!_devices.Refuse(id)) return Wrong(Texts.Tr("The request has expired: ask again"), 404);
        _ = CloseNoticeAsync(id, Texts.Tr("Refused."));
        _ = TellPagesAsync();
        return Ok(new { status = "ok" });
    }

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
        ClosePages();
        var telegram = !body.Telegram || await TelegramAsync(true);
        var tunnel = !body.Tunnel || (await _hub.RouteRawAsync("hephaestus", "/api/setup/tunnel", HttpMethod.Post, new { on = false }, timeoutSeconds: 30)).Status < 400;
        _logger.LogWarning("event=device_blocked others={Others} telegram={Telegram} tunnel={Tunnel}", body.Others, telegram, tunnel);
        return Ok(new { status = "ok", telegram, tunnel });      // false = asked and not done: the page says it
    }

    [HttpPost("{id}/unblock")]
    public IActionResult Unblock(string id, [FromBody] CodeBody body) => Stopped(body.Code) ?? Done(_devices.SetBlocked(id, false));

    /// <summary>Two lines are the same computer or phone: they become one.</summary>
    [HttpPost("{id}/join")]
    public IActionResult Join(string id, [FromBody] JoinBody body) => Who.Device.Length == 0
        ? Wrong(Texts.Tr("Do it from a recognised device"), 409) : Done(_devices.Join(id, body.With ?? ""));

    [HttpDelete("{id}")]
    public IActionResult Remove(string id)
    {
        var ok = _devices.Remove(id);
        if (ok) ClosePages();
        return Done(ok);
    }

    /// <summary>The pages a blocked or removed device has open are closed now, not at its next request.</summary>
    private void ClosePages()
    {
        var inside = _devices.Devices.Where(d => !d.Blocked).SelectMany(d => d.Names.Append(d.Id)).ToHashSet();
        _pages.Close(who => who is not (OpenPages.Telegram or "home" or "code") && !inside.Contains(who));
    }

    [HttpPost("telegram/resume")]
    public async Task<IActionResult> ResumeTelegram([FromBody] CodeBody body) =>
        Stopped(body.Code) is { } no ? no : await TelegramAsync(false) ? Ok(new { status = "ok" }) : Wrong(Texts.Tr("Telegram does not answer: try again"), 503);

    private async Task<bool> TelegramAsync(bool stop)
    {
        // Here first when stopping: the Mini App closes even if the bot does not answer.
        if (stop) { _devices.StopTelegram(true); _tokens.EndMiniApps(); _pages.Close(who => who == OpenPages.Telegram); }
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

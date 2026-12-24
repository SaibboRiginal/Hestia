namespace Hestia.WebUI.Controllers;

using System.Text.Json;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.WebUtilities;
using Hestia.WebUI.Services;

/// <summary>
/// Client plugins (docs/work/2026-10-17-client-plugins §4.7): catalog for the frontend, bundle files, and the
/// proxy a plugin uses to call ITS OWN module (paths under its manifest's <c>api_prefix</c>, 403 otherwise).
/// Browser → WebUI → Hub → module. Token-protected by the middleware (images accept <c>?token=</c>).
/// </summary>
[ApiController]
[Route("api/webui/plugins")]
public class PluginsController : ControllerBase
{
    private static readonly Dictionary<string, string> ContentTypes = new(StringComparer.OrdinalIgnoreCase)
    {
        [".js"] = "text/javascript", [".mjs"] = "text/javascript", [".css"] = "text/css",
        [".json"] = "application/json", [".svg"] = "image/svg+xml", [".map"] = "application/json",
    };

    private readonly HubClient _hub;
    private readonly PluginCatalog _catalog;
    private readonly DoneOnce _once;
    private readonly ILogger<PluginsController> _logger;

    public PluginsController(HubClient hub, PluginCatalog catalog, DoneOnce once, ILogger<PluginsController> logger)
    {
        _hub = hub;
        _catalog = catalog;
        _once = once;
        _logger = logger;
    }

    /// <summary>Hub catalog for client=webui (pages, widgets, quick actions, bundles, modules online state).</summary>
    [HttpGet("catalog")]
    public async Task<IActionResult> Catalog([FromQuery] bool fresh = false)
    {
        var cat = await _catalog.GetAsync(fresh, HttpContext.RequestAborted);
        return cat is JsonElement c ? Ok(c) : StatusCode(503, new { detail = Texts.Tr("Not available") });
    }

    /// <summary>A file of the module's WebUI bundle (fetched by the frontend, imported as a module).</summary>
    [HttpGet("{module}/bundle/{**file}")]
    public async Task<IActionResult> Bundle(string module, string file)
    {
        if (await _catalog.PrefixAsync(module, HttpContext.RequestAborted) is null) return NotFound();
        if (file.Contains("..") || !ContentTypes.TryGetValue(Path.GetExtension(file), out var ctype)) return NotFound();
        var (status, payload) = await _hub.RouteRawAsync(module, $"/ui/{PluginCatalog.Client}/{file}", HttpMethod.Get,
            timeoutSeconds: 15, ct: HttpContext.RequestAborted);
        if (status >= 400) return StatusCode(status == 404 ? 404 : 502, new { detail = Texts.Tr("Not available") });
        // Hub wraps non-JSON answers as {"raw": text}; JSON files come back parsed.
        var text = payload.ValueKind == JsonValueKind.Object && payload.TryGetProperty("raw", out var raw)
            ? raw.GetString() ?? "" : payload.GetRawText();
        Response.Headers.CacheControl = "no-cache";
        return Content(text, ctype);
    }

    /// <summary>Plugin → its own module. Method, query and JSON body are forwarded; the module's status is kept.</summary>
    [AcceptVerbs("GET", "POST", "PUT", "PATCH", "DELETE")]
    [Route("{module}/call/{**path}")]
    public async Task<IActionResult> Call(string module, string path)
    {
        var target = "/" + (path ?? "").TrimStart('/');
        var prefix = await _catalog.PrefixAsync(module, HttpContext.RequestAborted);
        if (prefix is null || !PluginCatalog.Allowed(prefix, target))
        {
            _logger.LogWarning("event=plugin_call_forbidden module={Module} path={Path}",
                LogText.Line(module), LogText.Line(target));
            return StatusCode(403, new { detail = "path not allowed for this plugin" });
        }
        object? body = null;
        if (Request.ContentLength > 0 || Request.Headers.TransferEncoding.Count > 0)
        {
            try { body = await JsonSerializer.DeserializeAsync<JsonElement>(Request.Body, cancellationToken: HttpContext.RequestAborted); }
            catch (JsonException) { return BadRequest(new { detail = "body must be JSON" }); }
        }
        var query = Request.Query.Where(kv => kv.Key != "token")
            .ToDictionary(kv => kv.Key, kv => kv.Value.ToString());
        // Marked on a device without network: it carries the moment of the tap, and a name of its own so that sending it
        // twice (the answer was lost on the way) does it once.
        var op = Request.Headers["X-Hestia-Op"].FirstOrDefault() ?? "";
        var at = Request.Headers["X-Hestia-At"].FirstOrDefault() ?? "";
        if (op.Length > 0 && !HttpMethods.IsGet(Request.Method))
        {
            if (op.Length > 64) return BadRequest(new { detail = "X-Hestia-Op too long" });
            var headers = at.Length is > 0 and < 40 ? new Dictionary<string, string> { ["X-Hestia-At"] = at } : null;
            // Not tied to the request: the phone may lose the network again while the module works.
            var (st, answer) = await _once.RunAsync(op, () => _hub.RouteRawAsync(module, Encoded(target),
                new HttpMethod(Request.Method), body, query, timeoutSeconds: 60, headers: headers));
            return StatusCode(st, answer);
        }
        // An action may ask the model (a week of meals, a gift, a letter): the modules wait up to two minutes for it.
        var (status, payload) = await _hub.RouteRawAsync(module, Encoded(target), new HttpMethod(Request.Method), body,
            query, timeoutSeconds: HttpMethods.IsGet(Request.Method) ? 30 : 130, ct: HttpContext.RequestAborted);
        return StatusCode(status, payload);
    }

    /// <summary>The path arrives decoded: a «?», «#» or «%» in it belongs to a name (a product, a search word) and is
    /// encoded again, or the module would get a cut name.</summary>
    private static string Encoded(string path) => path.Replace("%", "%25").Replace("%252F", "%2F")
        .Replace("%252f", "%2f").Replace("?", "%3F").Replace("#", "%23");

    /// <summary>Image served by the module as {mime, data_b64} (or {data_url}) → bytes, for &lt;img src&gt;.</summary>
    [HttpGet("{module}/image")]
    public async Task<IActionResult> Image(string module, [FromQuery] string path)
    {
        // Hub takes the query in the envelope: left inside the path, «?size=medium» or «&page=2» never reached the module.
        var parts = ("/" + (path ?? "").TrimStart('/')).Split('?', 2);
        var target = parts[0];
        var query = parts.Length < 2 ? null
            : QueryHelpers.ParseQuery(parts[1]).ToDictionary(kv => kv.Key, kv => kv.Value.ToString());
        var prefix = await _catalog.PrefixAsync(module, HttpContext.RequestAborted);
        if (prefix is null || !PluginCatalog.Allowed(prefix, target)) return StatusCode(403);
        var (status, payload) = await _hub.RouteRawAsync(module, target, HttpMethod.Get, query: query, timeoutSeconds: 20,
            ct: HttpContext.RequestAborted);
        if (status >= 400 || payload.ValueKind != JsonValueKind.Object) return StatusCode(status >= 400 ? status : 502);
        var mime = payload.TryGetProperty("mime", out var m) ? m.GetString() ?? "image/jpeg" : "image/jpeg";
        if (!mime.StartsWith("image/")) return StatusCode(415);
        var b64 = payload.TryGetProperty("data_b64", out var d) ? d.GetString() ?? "" : "";
        try
        {
            Response.Headers.CacheControl = "private, max-age=86400";
            return File(Convert.FromBase64String(b64), mime);
        }
        catch (FormatException) { return StatusCode(502); }
    }
}

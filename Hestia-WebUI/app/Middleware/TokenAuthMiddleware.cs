namespace Hestia.WebUI.Middleware;

using Hestia.WebUI.Services;

/// <summary>
/// Middleware that validates the WebUI access token on EVERY request.
/// Token is extracted from X-Access-Token header or ?token= query param.
/// Applied to all /api/webui/* paths. WebSocket auth is handled in the Hub.
/// Who enters is decided by <see cref="DeviceAccess"/>: recognised devices, Telegram's Mini App and, until the first
/// device is recognised, the home network.
/// </summary>
public class TokenAuthMiddleware
{
    private readonly RequestDelegate _next;

    public TokenAuthMiddleware(RequestDelegate next)
    {
        _next = next;
    }

    public async Task InvokeAsync(HttpContext context, PresencePinger presence,
        DeviceAccess access)
    {
        // Skip paths that don't require auth
        // Routing is case-insensitive: compare lowercase, or "/API/webui/…" would skip the check.
        var path = (context.Request.Path.Value ?? "").ToLowerInvariant();

        if (path == "/health" || path == "/api/logs/level" || path.StartsWith("/api/logs"))
        {
            await _next(context);
            return;
        }

        // Only protect /api/webui/ paths
        if (!path.StartsWith("/api/webui/"))
        {
            await _next(context);
            return;
        }

        // Allow login endpoint without token; /auth/access tells the browser whether it needs one; /i18n = fixed texts; the app manifest (name the owner chose)
        if (((path == "/api/webui/auth/login" || path == "/api/webui/auth/telegram") && context.Request.Method == "POST")
            || (path == "/api/webui/auth/access" && HttpMethods.IsGet(context.Request.Method))
            || ((path == "/api/webui/i18n" || path == "/api/webui/i18n.js" || path == "/api/webui/manifest.webmanifest"
                 || path == "/api/webui/secure" || path == "/api/webui/secure/file"      // the public half of the certificate of home
                 || path == "/api/webui/link/file"      // holds only the code written in the page
                 || path == "/api/webui/app/about" || path == "/api/webui/app/files")
                && HttpMethods.IsGet(context.Request.Method))
            // A device not recognised yet asks to enter and looks at its own request.
            || (path.StartsWith("/api/webui/phone/") && HttpMethods.IsGet(context.Request.Method))       // its own key, checked by who keeps it
            || ((path == "/api/webui/devices/ask" || path.StartsWith("/api/webui/devices/ask/") || path == "/api/webui/devices/back") && HttpMethods.IsPost(context.Request.Method)))
        {
            await _next(context);
            return;
        }

        // Admin API is internal-network only — called by Telegram, not the browser
        if (path.StartsWith("/api/webui/admin/"))
        {
            await _next(context);
            return;
        }

        // Read-only agenda ICS feed for phone calendars: dedicated key (WEBUI_ICS_KEY, >= 16 chars).
        if (path == "/api/webui/agenda/feed.ics" && context.Request.Method == "GET")
        {
            var icsKey = Environment.GetEnvironmentVariable("WEBUI_ICS_KEY") ?? "";
            var given = context.Request.Query["key"].FirstOrDefault() ?? "";
            if (icsKey.Length >= 16 && given.Length == icsKey.Length &&
                System.Security.Cryptography.CryptographicOperations.FixedTimeEquals(
                    System.Text.Encoding.UTF8.GetBytes(given), System.Text.Encoding.UTF8.GetBytes(icsKey)))
            {
                await _next(context);
                return;
            }
        }

        // Extract token from header or query string
        var token = context.Request.Headers["X-Access-Token"].FirstOrDefault()
                    ?? context.Request.Query["token"].FirstOrDefault()
                    ?? "";

        var entry = await access.EnterAsync(context, token);
        if (entry is null)
        {
            context.Response.StatusCode = 401;
            context.Response.ContentType = "application/json";
            await context.Response.WriteAsync(
                """{"detail":"Invalid or missing access token","access":"refused"}""");   // «access»: the site itself says no, not a module
            return;
        }

        context.Items[DeviceAccess.Item] = entry;
        if (entry.How == "device") access.Remember(context, token);

        // A user action (not a page view) counts as an interaction for the assistant presence.
        if (!HttpMethods.IsGet(context.Request.Method) && !HttpMethods.IsHead(context.Request.Method)
            && !HttpMethods.IsOptions(context.Request.Method) && !path.StartsWith("/api/webui/presence"))
            presence.Touch("ui");

        await _next(context);
    }
}

/// <summary>Extension method to register the middleware.</summary>
public static class TokenAuthMiddlewareExtensions
{
    public static IApplicationBuilder UseWebUITokenAuth(this IApplicationBuilder builder)
    {
        return builder.UseMiddleware<TokenAuthMiddleware>();
    }
}

using System.Text.Json;
using Hestia.WebUI.Hubs;
using Hestia.WebUI.Middleware;
using Hestia.WebUI.Services;

var builder = WebApplication.CreateBuilder(args);

// ── Configuration ──────────────────────────────────────────────────────────
builder.Services.Configure<WebUIOptions>(
    builder.Configuration.GetSection(WebUIOptions.Section));
builder.Services.Configure<HestiaOptions>(
    builder.Configuration.GetSection(HestiaOptions.Section));
// WebUI__SecretKey="" (compose default) must not replace the random key with an empty one.
builder.Services.PostConfigure<WebUIOptions>(o =>
{
    if (string.IsNullOrWhiteSpace(o.SecretKey))
        o.SecretKey = Convert.ToHexString(System.Security.Cryptography.RandomNumberGenerator.GetBytes(32));
});

var webuiOpts = builder.Configuration.GetSection(WebUIOptions.Section).Get<WebUIOptions>()!;
var hestiaOpts = builder.Configuration.GetSection(HestiaOptions.Section).Get<HestiaOptions>()!;

// ── Services ───────────────────────────────────────────────────────────────
builder.Services.AddSingleton<TokenManager>();
builder.Services.AddSingleton<SessionManager>();
builder.Services.AddSingleton<PublicUrlService>();
builder.Services.AddSingleton<PresencePinger>();
builder.Services.AddSingleton<WebUISettings>();
builder.Services.AddSingleton<LocalAccess>();
builder.Services.AddSingleton<HomeCertificate>();
builder.Services.AddSingleton(sp => new DeviceRegistry(sp.GetRequiredService<ILogger<DeviceRegistry>>()));
builder.Services.AddSingleton<DoneOnce>();   // what a phone sends twice is done once
builder.Services.AddSingleton<DeviceAccess>();
builder.Services.AddSingleton<OpenPages>();   // who is online now
builder.Services.AddSingleton<AppFiles>();
builder.Services.AddTransient<WayFromOutside>();
builder.Services.AddSingleton<PluginCatalog>();
builder.Services.AddSingleton<ChatQueueService>();
builder.Services.AddSingleton<Texts>();
builder.Services.AddHostedService<WebUISettingsRegistrar>();

// http as always (tunnel, phone app, first visit) and https with the certificate of home: microphone and pages kept
// offline. No certificate = http only, the site never stays closed for it.
builder.WebHost.ConfigureKestrel(k =>
{
    k.ListenAnyIP(webuiOpts.Port);
    var home = k.ApplicationServices.GetRequiredService<HomeCertificate>();
    if (home.Ready) k.ListenAnyIP(HomeCertificate.Port, l => l.UseHttps(h => h.ServerCertificateSelector = (_, name) => home.For(name)));
});

// No overall cap: each HubClient call sets its own deadline (quick reads 30 s, a route its timeout_seconds + 5).
// A fixed 30 s here cut the setup's long calls (a key re-creates Oracle, the tunnel downloads cloudflared) even when
// they asked for three minutes: «The request was canceled due to the configured HttpClient.Timeout of 30 seconds».
builder.Services.AddHttpClient<HubClient>(client =>
{
    client.Timeout = Timeout.InfiniteTimeSpan;
});

// OracleStreamService is registered as a typed HttpClient so it receives
// a properly-configured HttpClient with streaming-friendly timeout.
builder.Services.AddHttpClient<OracleStreamService>(client =>
{
    client.Timeout = TimeSpan.FromMinutes(5);
});

builder.Services.AddControllers()
    .AddJsonOptions(opts =>
    {
        opts.JsonSerializerOptions.PropertyNamingPolicy = JsonNamingPolicy.CamelCase;
        opts.JsonSerializerOptions.PropertyNameCaseInsensitive = true;
    });

builder.Services.AddSignalR(opts =>
    {
        // Default is 1 invocation per client: a running chat stream blocked
        // "cancel" and question answers until the stream ended.
        opts.MaximumParallelInvocationsPerClient = 4;
    })
    .AddJsonProtocol(opts =>
    {
        opts.PayloadSerializerOptions.PropertyNamingPolicy = JsonNamingPolicy.CamelCase;
        opts.PayloadSerializerOptions.PropertyNameCaseInsensitive = true;
    });

// Swagger (serves its own docs at :19015/swagger)
builder.Services.AddEndpointsApiExplorer();
builder.Services.AddSwaggerGen(opts =>
{
    opts.SwaggerDoc("v1", new()
    {
        Title = "Hestia WebUI",
        Version = "v1",
        Description = "Web-based chat interface for Hestia. Admin endpoints for token management."
    });
});

// The phone app lives at its own fixed address: its requests are signed (DeviceAccess), never let in for being at home.
static bool KnownPage(string origin) => DeviceAccess.AppOrigins.Contains(origin) || Uri.TryCreate(origin, UriKind.Absolute, out var u) && LocalAccess.IsHomeHost(u.Host);

// ── CORS ───────────────────────────────────────────────────────────────────
builder.Services.AddCors(opts =>
{
    opts.AddDefaultPolicy(policy =>
    {
        // Pages of home only (this site's own pages need no CORS): any other site open in the same browser must not
        // read the answers, that at home come without a token.
        policy.SetIsOriginAllowed(KnownPage).AllowAnyHeader().AllowAnyMethod().SetPreflightMaxAge(TimeSpan.FromHours(2));
    });
    opts.AddPolicy("SignalR", policy =>
    {
        policy.SetIsOriginAllowed(KnownPage)
              .AllowAnyHeader().AllowAnyMethod().AllowCredentials();
    });
});

var app = builder.Build();
app.Services.GetRequiredService<Texts>();   // Texts.Tr works from here on (owner-language texts of the backend)

// ── Swagger UI ─────────────────────────────────────────────────────────────
app.UseSwagger();
app.UseSwaggerUI(opts =>
{
    opts.SwaggerEndpoint("/swagger/v1/swagger.json", "Hestia WebUI v1");
    opts.RoutePrefix = "swagger";
});

// ── Host header auto-detection (Cloudflare tunnel public URL) ──────────────
app.Use(async (context, next) =>
{
    var publicUrl = context.RequestServices.GetRequiredService<PublicUrlService>();
    var host = context.Request.Host.Value ?? "";
    var scheme = context.Request.Headers["X-Forwarded-Proto"].FirstOrDefault()
                 ?? context.Request.Scheme;
    var viaCloudflare = context.Request.Headers.ContainsKey("Cf-Connecting-Ip");
    publicUrl.TryDetectFromHost(host, scheme, viaCloudflare);
    if (!viaCloudflare && LocalAccess.IsPrivate(context.Connection.RemoteIpAddress))
        context.RequestServices.GetRequiredService<HomeCertificate>().Seen(context.Request.Host.Host);
    await next();
});

// ── Startup: Discover Oracle & Register on Hub ─────────────────────────────
using (var scope = app.Services.CreateScope())
{
    var logger = scope.ServiceProvider.GetRequiredService<ILogger<Program>>();

    // The site never waits for the assistant's brain: without it the pages work and the chat queues the messages
    // (before, it stayed closed for up to two minutes at every start with Oracle down).

    // Token state is restored by TokenManager from /app/data (volume), not from Archive.

    var payload = new
    {
        name = hestiaOpts.ServiceName,
        base_url = hestiaOpts.ServiceBaseUrl,
        health_endpoint = "/health",
        service_type = hestiaOpts.ServiceType,
        service_version = hestiaOpts.ServiceVersion,
        tags = hestiaOpts.ServiceTags.Split(',').Select(t => t.Trim()).Where(t => t.Length > 0).ToList(),
        topology_tags = hestiaOpts.ServiceTopologyTags.Split(',').Select(t => t.Trim()).Where(t => t.Length > 0).ToList(),
        capabilities = new
        {
            interface_type = "web",
            swagger_endpoint = $"{hestiaOpts.ServiceBaseUrl}/swagger",
            // Hermes delivers every notification here (SPEC hermes-global-notifications).
            notify_endpoint = "/api/notify",
            // Chronos calls it when Oracle is back (SPEC oracle-offline): answer the queued chat messages.
            chat_queue_drain = "/api/chat-queue/drain",
            // Assistant tools: widget catalog + dashboards (client plugins SPEC §4.6), next to Themis'.
            // /api/ai/mcp: the WebUI's own module tools. /mcp is the public door for external AIs.
            mcp_endpoint = $"{hestiaOpts.ServiceBaseUrl.TrimEnd('/')}/api/ai/mcp",
            module_tool_domains = new[] { "system", "settings" },
            // The assistant gets these tools when the message is about settings (Oracle's areas, module_registry).
            owns_tool_domains = new[] { "settings" },
            title = "Site",
            when_to_use = "the pages of the site: boxes (widgets) on Home and on the other pages",
            manual = "webui_widgets = the boxes that exist, webui_dashboards = the pages as they are now. To add, move or " +
                     "remove a box: read both, then settings_propose key=webui.dashboards with the WHOLE object.",
            // Voice uses (voice dossier §5): the voice module shows them in «Engines» with chain and mode.
            voice_usecases = Hestia.WebUI.Controllers.VoiceController.UseCases,
        }
    };
    var payloadJson = JsonSerializer.Serialize(payload);
    var httpFactory = app.Services.GetRequiredService<IHttpClientFactory>();

    async Task<bool> RegisterOnHubAsync()
    {
        try
        {
            var content = new StringContent(payloadJson, System.Text.Encoding.UTF8, "application/json");
            var resp = await httpFactory.CreateClient().PostAsync($"{hestiaOpts.HubApiUrl}/registry/register", content);
            if (resp.IsSuccessStatusCode) return true;
            logger.LogWarning("event=hub_registration_failed status={Status} body={Body}", (int)resp.StatusCode, await resp.Content.ReadAsStringAsync());
        }
        catch (Exception ex)
        {
            logger.LogWarning(ex, "event=hub_registration_failed_non_fatal");
        }
        return false;
    }

    if (await RegisterOnHubAsync())
        logger.LogInformation("event=registered_on_hub hub={Hub} service={Svc}", hestiaOpts.HubApiUrl, hestiaOpts.ServiceName);
    // Messages queued while Oracle was offline (and the WebUI was down too) get their answer now.
    app.Services.GetRequiredService<ChatQueueService>().DrainInBackground("startup");

    // Keepalive like the Python services: the Hub marks a service offline after 180 s without a registration
    // and forgets it on restart. The WebUI registered only once (found by the cloud test bench, 2026-10-19).
    _ = Task.Run(async () =>
    {
        using var timer = new PeriodicTimer(TimeSpan.FromSeconds(60));
        try
        {
            while (await timer.WaitForNextTickAsync(app.Lifetime.ApplicationStopping))
            {
                await RegisterOnHubAsync();
                try { await app.Services.GetRequiredService<WayFromOutside>().FollowAsync(); }
                catch (Exception ex) when (ex is not OperationCanceledException) { logger.LogWarning("[🔄] event=way_follow_failed error={Error}", ex.Message); }
            }
        }
        catch (OperationCanceledException) { /* shutting down */ }
    });
}

// ── Middleware Pipeline ────────────────────────────────────────────────────
app.UseCors();

app.Use(async (context, next) =>
{
    // The page on http asks the same site on https whether this device trusts it already (core/secure-address.ts).
    var name = context.Request.Host.Host;
    var secure = LocalAccess.IsHomeHost(name) ? $" https://{name}:{HomeCertificate.PublicPort}" : "";
    context.Response.Headers["X-Content-Type-Options"] = "nosniff";
    context.Response.Headers["Referrer-Policy"] = "no-referrer";
    context.Response.Headers["Content-Security-Policy"] =
        // blob: = module plugin bundles (fetched with the token, imported as blob modules); https: images =
        // photos a module shows from the web (e.g. Scout listing photos). Client plugins SPEC §4.3.
        // frame-ancestors: only Telegram Web/Desktop may embed the page (Mini App, docs/work/2026-10-23-telegram-from-scratch);
        // it replaces X-Frame-Options DENY, which cannot name an allowed origin.
        // media-src blob: = every sound the site plays (Listen, voice messages, Talk, the setup's voice try) is a
        // blob URL; without it default-src 'self' blocks them and the browser plays nothing (2026-11-07).
        "default-src 'self'; script-src 'self' 'unsafe-inline' blob:; " +
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; " +
        "font-src 'self' https://fonts.gstatic.com; connect-src 'self' ws: wss:" + secure + "; " +
        "img-src 'self' data: blob: https:; media-src 'self' blob: data:; frame-src 'none'; object-src 'none'; " +
        "frame-ancestors 'self' https://web.telegram.org https://*.telegram.org";
    await next();
});

app.UseWebUITokenAuth();
app.MapControllers();

// ── SignalR Hub ────────────────────────────────────────────────────────────
app.MapHub<ChatHub>("/hubs/chat").RequireCors("SignalR");

// ── Health Endpoint ────────────────────────────────────────────────────────
app.MapGet("/health", () => new
{
    status = "ok",
    service = hestiaOpts.ServiceName,
    version = hestiaOpts.ServiceVersion,
    service_type = hestiaOpts.ServiceType,
    tags = hestiaOpts.ServiceTags.Split(',').Select(t => t.Trim()).Where(t => t.Length > 0).ToList(),
});

// ── Static Files (Angular build output) ────────────────────────────────────
var staticDir = Path.Combine(app.Environment.ContentRootPath, webuiOpts.StaticDir);
if (Directory.Exists(staticDir))
{
    // index.html must never be cached: it names the hashed bundles, and a stale copy keeps running the
    // old app after an update (e.g. the old login flow). Hashed .js/.css stay cacheable.
    // sw.js and the plugin SDK runtime (/plugins/_sdk/) are not hashed either: always revalidated.
    var types = new Microsoft.AspNetCore.StaticFiles.FileExtensionContentTypeProvider();
    types.Mappings[".webmanifest"] = "application/manifest+json";
    var staticOpts = new StaticFileOptions
    {
        ContentTypeProvider = types,
        OnPrepareResponse = ctx =>
        {
            var name = ctx.File.Name;
            if (name.EndsWith(".html", StringComparison.OrdinalIgnoreCase) || name == "sw.js" || name.EndsWith(".webmanifest"))
                ctx.Context.Response.Headers.CacheControl = "no-cache, no-store, must-revalidate";
            else if (ctx.Context.Request.Path.StartsWithSegments("/plugins/_sdk"))
                ctx.Context.Response.Headers.CacheControl = "no-cache";
        },
    };
    app.UseDefaultFiles();
    app.UseStaticFiles(staticOpts);
    app.MapFallbackToFile("index.html", staticOpts);
}

app.MapGet("/api/logs/level", () => new { level = "Information" });
app.MapPost("/api/logs/level", (LevelRequest req) =>
{
    app.Logger.LogInformation("event=log_level_change_requested level={Level}", LogText.Line(req.Level));
    return Results.Ok(new { status = "ok", level = req.Level });
});

var port = webuiOpts.Port;
app.Logger.LogInformation("event=webui_startup service={Svc} version={Ver} port={Port}", hestiaOpts.ServiceName, hestiaOpts.ServiceVersion, port);

app.Run();

record LevelRequest(string Level);

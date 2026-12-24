namespace Hestia.WebUI.Services;

using System.Collections.Concurrent;
using System.Text.Json;

/// <summary>
/// What a device sends again because it never heard the answer is done once (docs/work/2026-12-24-app-on-phone-and-tablet
/// §3.3): the name of each thing already done is kept 90 days, also across restarts. What failed can be sent again.
/// </summary>
public class DoneOnce
{
    private static readonly TimeSpan Kept = TimeSpan.FromDays(90);
    private static readonly JsonElement Again = JsonSerializer.SerializeToElement(new { already_done = true });

    private readonly string _file;
    private readonly ILogger<DoneOnce> _logger;
    private readonly Dictionary<string, long> _done = new();
    private readonly ConcurrentDictionary<string, Lazy<Task<(int, JsonElement)>>> _running = new();

    public DoneOnce(ILogger<DoneOnce> logger) : this(logger, Environment.GetEnvironmentVariable("WEBUI_DONE_FILE") ?? "/app/data/done.json") { }

    internal DoneOnce(ILogger<DoneOnce> logger, string file)
    {
        _logger = logger;
        _file = file;
        try { if (File.Exists(file)) _done = JsonSerializer.Deserialize<Dictionary<string, long>>(File.ReadAllText(file)) ?? new(); }
        catch (Exception ex) { _logger.LogWarning("[🔄] event=done_unreadable error={Error} fallback=empty", ex.Message); }
    }

    public async Task<(int Status, JsonElement Payload)> RunAsync(string op, Func<Task<(int, JsonElement)>> act)
    {
        lock (_done) if (_done.ContainsKey(op)) return (200, Again);
        var run = _running.GetOrAdd(op, _ => new Lazy<Task<(int, JsonElement)>>(async () =>
        {
            var (status, payload) = await act();
            if (status < 400) Remember(op);
            return (status, payload);
        }));
        try { return await run.Value; }
        finally { _running.TryRemove(op, out _); }
    }

    private void Remember(string op)
    {
        lock (_done)
        {
            _done[op] = DateTimeOffset.UtcNow.ToUnixTimeSeconds();
            var old = DateTimeOffset.UtcNow.Subtract(Kept).ToUnixTimeSeconds();
            foreach (var k in _done.Where(d => d.Value < old).Select(d => d.Key).ToList()) _done.Remove(k);
            try
            {
                Directory.CreateDirectory(Path.GetDirectoryName(_file)!);
                File.WriteAllText(_file + ".tmp", JsonSerializer.Serialize(_done));
                File.Move(_file + ".tmp", _file, true);
            }
            catch (Exception ex) { _logger.LogWarning("[🔄] event=done_not_saved error={Error}", ex.Message); }
        }
    }
}

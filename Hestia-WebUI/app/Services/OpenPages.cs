namespace Hestia.WebUI.Services;

using System.Collections.Concurrent;

/// <summary>Who has the site or the app open now: one entry for each live connection (ChatHub), with the device it
/// belongs to. Also how the pages of a device that is blocked or removed are closed at once.</summary>
public class OpenPages
{
    public const string Telegram = "telegram";      // a page opened inside Telegram: no device of its own
    private readonly ConcurrentDictionary<string, (string Who, Action Close)> _open = new();

    public void Add(string connection, Entry entry, Action close) => _open[connection] = (entry.Device.Length > 0 ? entry.Device : entry.How, close);
    public void Remove(string connection) => _open.TryRemove(connection, out _);
    public bool Has(string who) => _open.Values.Any(p => p.Who == who);
    public void Close(Func<string, bool> which) { foreach (var p in _open.Values.Where(p => which(p.Who))) p.Close(); }
}

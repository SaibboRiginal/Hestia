namespace Hestia.WebUI.Services;

using System.Security.Cryptography;
using System.Text;
using Microsoft.Extensions.Options;

/// <summary>
/// The pages of this Hestia, for the phone app (docs/work/2026-12-24-app-on-phone-and-tablet, step E): the published app
/// is only a door, the pages come from here and are kept on the device. So they are always the ones of the installed
/// version, and the app checks each file against this list, signed by Hestia.
/// </summary>
public class AppFiles
{
    private readonly Lazy<(string Version, object[][] Files)> _made;

    public AppFiles(IWebHostEnvironment env, IOptions<WebUIOptions> options) =>
        _made = new(() => Read(Path.Combine(env.ContentRootPath, options.Value.StaticDir)));

    public string Version => _made.Value.Version;
    /// <summary>[path, sha256, size] of each file.</summary>
    public object[][] Files => _made.Value.Files;

    internal static (string, object[][]) Read(string root)
    {
        if (!Directory.Exists(root)) return ("", Array.Empty<object[]>());
        var files = Directory.EnumerateFiles(root, "*", SearchOption.AllDirectories)
            .Select(f => (Path: "/" + Path.GetRelativePath(root, f).Replace('\\', '/'), Full: f))
            .Where(f => f.Path != "/sw.js" && !f.Path.EndsWith(".map") && !f.Path.EndsWith(".gz") && !f.Path.EndsWith(".br"))   // the app has its own worker
            .OrderBy(f => f.Path, StringComparer.Ordinal)
            .Select(f => { var data = File.ReadAllBytes(f.Full); return new object[] { f.Path, Convert.ToHexStringLower(SHA256.HashData(data)), data.Length }; })
            .ToArray();
        var all = SHA256.HashData(Encoding.UTF8.GetBytes(string.Join('\n', files.Select(f => $"{f[0]} {f[1]}"))));
        return (Convert.ToHexStringLower(all)[..12], files);
    }
}

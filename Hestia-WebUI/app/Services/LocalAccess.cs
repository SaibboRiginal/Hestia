namespace Hestia.WebUI.Services;

using System.Net;

/// <summary>
/// Decides whether a request comes from the home network (no access token needed) or from outside
/// (Cloudflare tunnel → token required). SPEC docs/work/2026-10-11-webui-local-access.
///
/// Local only when ALL hold — anything doubtful needs the token:
/// 1. Themis <c>webui.auth.local_without_token</c> is on;
/// 2. no proxy/tunnel header. Cloudflare's edge always adds Cf-Connecting-Ip / Cf-Ray / Cdn-Loop and a
///    client cannot strip them, so only their ABSENCE grants access: forging one only adds the token;
/// 3. Host is not a public tunnel host (cloudflared forwards the tunnel hostname);
/// 4. the page that runs the script is this site or a page of home (<c>Origin</c>), and the address asked for is a home
///    name: a page of any other site open in the same browser could otherwise read and change everything;
/// 5. the TCP peer is loopback/private. No forwarded-headers middleware runs, so it can't be forged.
/// Never port-forward 19015 on the router: external access goes through the tunnel only.
/// </summary>
public class LocalAccess
{
    private static readonly string[] ProxyHeaders =
    {
        "Cf-Connecting-Ip", "Cf-Connecting-Ipv6", "Cf-Ray", "Cf-Ipcountry", "Cf-Visitor", "Cf-Warp-Tag-Id",
        "Cdn-Loop", "True-Client-Ip", "X-Forwarded-For", "X-Forwarded-Host", "X-Forwarded-Proto",
        "X-Real-Ip", "Forwarded",
    };

    private readonly WebUISettings _settings;
    private readonly PublicUrlService _publicUrl;

    public LocalAccess(WebUISettings settings, PublicUrlService publicUrl)
    {
        _settings = settings;
        _publicUrl = publicUrl;
    }

    /// <summary>True when the request may skip the access token (see class summary).</summary>
    public bool IsLocal(HttpContext? context) => Reason(context) == "local";

    /// <summary>"local", or why the token is required (for logs and /auth/access).</summary>
    public string Reason(HttpContext? context)
    {
        if (context is null) return "no_context";
        if (!_settings.LocalWithoutToken) return "setting_off";
        if (HasProxyHeaders(context.Request)) return "proxied";
        if (_publicUrl.IsPublicHost(context.Request.Host.Host)) return "public_host";
        if (!SameOrHomeOrigin(context.Request)) return "foreign_page";
        if (!IsHomeHost(context.Request.Host.Host)) return "unknown_host";
        if (!IsPrivate(context.Connection.RemoteIpAddress)) return "public_address";
        return "local";
    }

    /// <summary>Asked through the tunnel's name.</summary>
    public bool IsPublicHost(HttpContext context) => _publicUrl.IsPublicHost(context.Request.Host.Host);

    /// <summary>Request went through Cloudflare or any reverse proxy.</summary>
    public static bool HasProxyHeaders(HttpRequest req) => ProxyHeaders.Any(h => req.Headers.ContainsKey(h));

    private static readonly string[] HomeSuffixes = { ".local", ".lan", ".home", ".internal", ".localhost", ".home.arpa" };

    /// <summary>A name of the home network: localhost, a private address, a name without dots (my-pc) or .local, .lan…
    /// Same rule as <c>hestia_common.web_origin.is_home_host</c>.</summary>
    public static bool IsHomeHost(string? host)
    {
        var name = (host ?? "").Trim().Trim('[', ']').TrimEnd('.').ToLowerInvariant();
        if (name.Length == 0) return false;
        if (IPAddress.TryParse(name, out var ip))
        {
            if (ip.IsIPv4MappedToIPv6) ip = ip.MapToIPv4();
            var b = ip.GetAddressBytes();
            // 169.254 = no router; 100.64/10 = the private network between the owner's devices (Tailscale).
            return IsPrivate(ip) || (b.Length == 4 && ((b[0] == 169 && b[1] == 254) || (b[0] == 100 && b[1] is >= 64 and <= 127)));
        }
        return !name.Contains('.') || HomeSuffixes.Any(name.EndsWith);
    }

    /// <summary>The page a script runs on may call here: no <c>Origin</c> (not a script), a page of home, or this very site.</summary>
    public static bool SameOrHomeOrigin(HttpRequest req)
    {
        var origin = req.Headers.Origin.FirstOrDefault();
        if (string.IsNullOrEmpty(origin)) return true;
        return Uri.TryCreate(origin, UriKind.Absolute, out var u) && u.Scheme is "http" or "https" && u.Host.Length > 0
            && (IsHomeHost(u.Host) || string.Equals(u.Authority, req.Host.Value, StringComparison.OrdinalIgnoreCase));
    }

    /// <summary>The networks of this container, each with the address Docker answers from (the gateway).</summary>
    private static readonly List<(IPNetwork Net, IPAddress Gateway)> OwnNetworks =
        Environment.GetEnvironmentVariable("DOTNET_RUNNING_IN_CONTAINER") != "true" ? [] :
        System.Net.NetworkInformation.NetworkInterface.GetAllNetworkInterfaces()
            .SelectMany(n => n.GetIPProperties().UnicastAddresses
                .Where(a => a.Address.AddressFamily == System.Net.Sockets.AddressFamily.InterNetwork && !IPAddress.IsLoopback(a.Address))
                .Select(a =>
                {
                    var net = new IPNetwork(Masked(a.Address, a.PrefixLength), a.PrefixLength);
                    var gateway = n.GetIPProperties().GatewayAddresses.Select(g => g.Address).FirstOrDefault(net.Contains);
                    return (net, gateway ?? First(net));     // only one network has the way out: elsewhere Docker takes the first address
                }))
            .ToList();

    private static IPAddress First(IPNetwork net)
    {
        var b = net.BaseAddress.GetAddressBytes();
        b[3]++;
        return new IPAddress(b);
    }

    /// <summary>This container or one beside it on Hestia's own network. Never the home network: what comes through the
    /// published port has the address of another network, or of the gateway when Docker hides it.</summary>
    public static bool IsInside(IPAddress? ip)
    {
        if (ip is null) return false;
        if (ip.IsIPv4MappedToIPv6) ip = ip.MapToIPv4();
        if (IPAddress.IsLoopback(ip)) return true;
        return OwnNetworks.Any(n => n.Net.Contains(ip) && !ip.Equals(n.Gateway));
    }

    private static IPAddress Masked(IPAddress ip, int prefix)
    {
        var b = ip.GetAddressBytes();
        for (var i = 0; i < b.Length; i++)
        {
            var bits = Math.Clamp(prefix - i * 8, 0, 8);
            b[i] &= (byte)(0xFF << (8 - bits));
        }
        return new IPAddress(b);
    }

    /// <summary>Loopback, RFC 1918 or IPv6 ULA/link-local address.</summary>
    public static bool IsPrivate(IPAddress? ip)
    {
        if (ip is null) return false;
        if (ip.IsIPv4MappedToIPv6) ip = ip.MapToIPv4();
        if (IPAddress.IsLoopback(ip)) return true;
        var b = ip.GetAddressBytes();
        if (b.Length == 4)
            return b[0] == 10 || (b[0] == 172 && b[1] >= 16 && b[1] <= 31) || (b[0] == 192 && b[1] == 168);
        return ip.IsIPv6LinkLocal || ip.IsIPv6UniqueLocal;
    }
}

namespace Hestia.WebUI.Services;

using System.Collections.Concurrent;
using System.Formats.Asn1;
using System.Net;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using System.Text.Json;

/// <summary>
/// The certificate of home (docs/work/2027-01-01-everything-from-the-page §3.1): without https a browser gives no
/// microphone and keeps no page offline. Hestia makes her own authority once, kept in the data volume, and signs with it
/// one certificate for each address of home she is asked at. Every computer trusts the authority once (SecureController).
///
/// The authority is made so that it can vouch only for addresses of home (name constraints): whoever stole its key could
/// not pretend to be a bank. One already there (<c>root.pem</c> + <c>root.key</c>, brought by the installer from an https
/// set up by hand) is used as it is: who trusted it has nothing to do again.
/// </summary>
public sealed class HomeCertificate
{
    /// <summary>Where https listens inside the container.</summary>
    public const int Port = 19443;
    private const int MostAddresses = 24, MostNames = 64;
    private static readonly string[] HomeDomains = { "local", "lan", "home", "internal", "localhost", "home.arpa" };

    /// <summary>The https port as the home network sees it (443 when the installer found it free).</summary>
    public static readonly int PublicPort = int.TryParse(Environment.GetEnvironmentVariable("WEBUI_HTTPS_PORT"), out var p) ? p : Port;

    private readonly string _dir;
    private readonly ILogger<HomeCertificate> _logger;
    private readonly X509Certificate2? _root;
    private readonly ConcurrentDictionary<string, X509Certificate2> _signed = new();
    private readonly List<string> _addresses = new();

    public HomeCertificate(ILogger<HomeCertificate> logger)
        : this(logger, Environment.GetEnvironmentVariable("WEBUI_HTTPS_DIR") ?? "/app/data/https") { }

    internal HomeCertificate(ILogger<HomeCertificate> logger, string dir)
    {
        _logger = logger;
        _dir = dir;
        try
        {
            Directory.CreateDirectory(dir);
            _root = Load() ?? Create();
            if (File.Exists(AddressesFile))
                _addresses = JsonSerializer.Deserialize<List<string>>(File.ReadAllText(AddressesFile)) ?? new();
        }
        catch (Exception ex) { _logger.LogWarning("[🔄] event=home_certificate_failed error={Error} fallback=http_only", LogText.Line(ex.Message)); }
    }

    private string RootFile => Path.Combine(_dir, "root.pem");
    private string KeyFile => Path.Combine(_dir, "root.key");
    private string AddressesFile => Path.Combine(_dir, "addresses.json");

    /// <summary>False = http only: the site works, the microphone from other devices does not.</summary>
    public bool Ready => _root is not null;

    /// <summary>The authority to trust, without its key.</summary>
    public byte[] Root => _root!.Export(X509ContentType.Cert);

    public string Name => _root!.GetNameInfo(X509NameType.SimpleName, false);

    private X509Certificate2? Load()
    {
        if (!File.Exists(RootFile) || !File.Exists(KeyFile)) return null;
        try
        {
            var root = X509Certificate2.CreateFromPemFile(RootFile, KeyFile);
            if (root.NotAfter > DateTime.Now.AddDays(30)) return root;
            _logger.LogWarning("[🔄] event=home_certificate_old until={Until} action=new_one", root.NotAfter);
        }
        catch (Exception ex) when (ex is CryptographicException or ArgumentException)
        {
            _logger.LogWarning("[🔄] event=home_certificate_unreadable error={Error} action=new_one", LogText.Line(ex.Message));
        }
        return null;
    }

    private X509Certificate2 Create()
    {
        using var key = ECDsa.Create(ECCurve.NamedCurves.nistP256);
        var id = Convert.ToHexString(RandomNumberGenerator.GetBytes(2));
        var request = new CertificateRequest($"CN=Hestia Home {id}", key, HashAlgorithmName.SHA256);
        request.CertificateExtensions.Add(new X509BasicConstraintsExtension(true, true, 0, true));
        request.CertificateExtensions.Add(new X509KeyUsageExtension(X509KeyUsageFlags.KeyCertSign | X509KeyUsageFlags.CrlSign, true));
        request.CertificateExtensions.Add(new X509SubjectKeyIdentifierExtension(request.PublicKey, false));
        request.CertificateExtensions.Add(OnlyHome());
        var now = DateTimeOffset.UtcNow;
        var root = request.CreateSelfSigned(now.AddDays(-1), now.AddYears(10));
        // The key first: a stop in between leaves no authority without its key.
        SafeFile.WriteAllText(KeyFile, key.ExportPkcs8PrivateKeyPem(), ownerOnly: true);
        SafeFile.WriteAllText(RootFile, root.ExportCertificatePem());
        _logger.LogInformation("event=home_certificate_made name=\"{Name}\" until={Until}", root.Subject, root.NotAfter);
        return root;
    }

    /// <summary>RFC 5280 name constraints: the names and the private networks of a home, nothing else.</summary>
    private static X509Extension OnlyHome()
    {
        var w = new AsnWriter(AsnEncodingRules.DER);
        void Subtree(int tag, Action<Asn1Tag> value) { using (w.PushSequence()) value(new Asn1Tag(TagClass.ContextSpecific, tag)); }
        using (w.PushSequence())
        using (w.PushSequence(new Asn1Tag(TagClass.ContextSpecific, 0)))
        {
            foreach (var d in HomeDomains) Subtree(2, t => w.WriteCharacterString(UniversalTagNumber.IA5String, d, t));
            foreach (var net in new[] { "127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "100.64.0.0/10",
                                        "::1/128", "fc00::/7", "fe80::/10" })
            {
                var n = IPNetwork.Parse(net);
                var address = n.BaseAddress.GetAddressBytes();
                var mask = new byte[address.Length];
                for (var bit = 0; bit < n.PrefixLength; bit++) mask[bit / 8] |= (byte)(0x80 >> (bit % 8));
                Subtree(7, t => w.WriteOctetString(address.Concat(mask).ToArray(), t));
            }
        }
        return new X509Extension("2.5.29.30", w.Encode(), true);
    }

    /// <summary>An address of home the site was opened at on http: by number a browser does not say which one it wants, so the
    /// certificate without a name holds them all.</summary>
    public void Seen(string host)
    {
        if (!Ready || !IPAddress.TryParse(host, out _) || !LocalAccess.IsHomeHost(host)) return;
        lock (_addresses)
        {
            if (_addresses.Contains(host)) return;
            _addresses.Add(host);
            if (_addresses.Count > MostAddresses) _addresses.RemoveAt(0);
            _signed.TryRemove("", out _);
            try { SafeFile.WriteAllText(AddressesFile, JsonSerializer.Serialize(_addresses)); }
            catch (Exception ex) { _logger.LogWarning("[🔄] event=home_address_not_saved error={Error}", LogText.Line(ex.Message)); }
        }
    }

    /// <summary>The certificate for the name the browser asks for (none = an address by number).</summary>
    public X509Certificate2? For(string? name)
    {
        if (_root is null) return null;
        name = (name ?? "").TrimEnd('.').ToLowerInvariant();
        if (name.Length > 0 && !LocalAccess.IsHomeHost(name)) name = "";
        if (_signed.TryGetValue(name, out var kept) && kept.NotAfter > DateTime.Now.AddDays(7)) return kept;
        if (_signed.Count > MostNames) _signed.Clear();
        return _signed[name] = Sign(name);
    }

    private X509Certificate2 Sign(string name)
    {
        using var key = ECDsa.Create(ECCurve.NamedCurves.nistP256);
        var request = new CertificateRequest($"CN={(name.Length > 0 && name.Length <= 64 ? name : "Hestia")}", key, HashAlgorithmName.SHA256);
        var names = new SubjectAlternativeNameBuilder();
        if (name.Length > 0) names.AddDnsName(name);
        else
        {
            names.AddDnsName("localhost");
            names.AddIpAddress(IPAddress.Loopback);
            lock (_addresses) foreach (var a in _addresses) names.AddIpAddress(IPAddress.Parse(a));
        }
        request.CertificateExtensions.Add(names.Build());
        request.CertificateExtensions.Add(new X509BasicConstraintsExtension(false, false, 0, true));
        request.CertificateExtensions.Add(new X509KeyUsageExtension(X509KeyUsageFlags.DigitalSignature, true));
        request.CertificateExtensions.Add(new X509EnhancedKeyUsageExtension(new OidCollection { new("1.3.6.1.5.5.7.3.1") }, false));
        request.CertificateExtensions.Add(X509AuthorityKeyIdentifierExtension.CreateFromCertificate(_root!, true, false));
        var now = DateTimeOffset.UtcNow;
        var from = now.AddDays(-1);
        if (from < _root!.NotBefore) from = _root.NotBefore;   // one brought from elsewhere may have been made today
        var until = now.AddDays(397);
        if (until > _root.NotAfter) until = _root.NotAfter;
        using var signed = request.Create(_root, from, until, RandomNumberGenerator.GetBytes(16));
        return signed.CopyWithPrivateKey(key);
    }
}

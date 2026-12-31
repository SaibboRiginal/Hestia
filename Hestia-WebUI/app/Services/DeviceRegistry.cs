namespace Hestia.WebUI.Services;

using System.Collections.Concurrent;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

/// <summary>Words of Hestia with its signature: who has its public key knows they were not made or changed by others.</summary>
public record Sealed(string Signed, string Sign, string Key = "") { public Sealed With(string key) => this with { Key = key }; }

/// <summary>
/// The owner's recognised devices (docs/work/2026-12-24-app-on-phone-and-tablet §3.4): who may enter, with what.
/// - the phone app (https page) holds a P-256 key that cannot be read out; every request is signed and used once;
/// - the site on plain http has no WebCrypto: it holds a long random secret of its own (only its hash is kept here).
/// A new device waits for a yes, from a recognised one or from Telegram; from outside home it then writes the
/// authenticator's code too, when an authenticator is linked.
/// Until the first device is recognised the home network enters as before; from then on every device needs approval.
/// Kept in <c>devices.json</c> next to the token state, never in Archive (readable by the assistant's tools).
/// </summary>
public class DeviceRegistry
{
    public const int MaxPending = 5;
    public static readonly TimeSpan PendingLife = TimeSpan.FromMinutes(10);
    public static readonly TimeSpan ClockSlack = TimeSpan.FromMinutes(5);
    private static readonly TimeSpan TicketLife = TimeSpan.FromSeconds(60);
    private const int MaxVisits = 10, MaxNonces = 50_000, WrongCodes = 5, MaxSecrets = 8, WrongRecovery = 5;

    private readonly ILogger<DeviceRegistry> _logger;
    private readonly string _file;
    private readonly Func<DateTime> _now;
    private readonly object _lock = new();
    private State _state = new();
    private readonly Dictionary<string, Request> _pending = new();
    private readonly Dictionary<string, (string Device, DateTime Until)> _tickets = new();
    private readonly ConcurrentDictionary<string, DateTime> _nonces = new();
    private readonly List<DateTime> _wrong = new();
    private string _newSecret = "";          // authenticator being linked, not confirmed yet
    private DateTime _savedVisits = DateTime.MinValue;

    public DeviceRegistry(ILogger<DeviceRegistry> logger, string? file = null, Func<DateTime>? now = null)
    {
        _logger = logger;
        _now = now ?? (() => DateTime.UtcNow);
        _file = file ?? Environment.GetEnvironmentVariable("WEBUI_DEVICES_FILE") ?? "/app/data/devices.json";
        if (!File.Exists(_file)) return;
        // An unreadable file stops the start: opening the house to everybody because of it would be worse.
        _state = JsonSerializer.Deserialize<State>(File.ReadAllText(_file)) ?? throw new InvalidDataException(_file);
        _logger.LogInformation("event=devices_loaded count={Count}", _state.Devices.Count);
    }

    // ── What is kept ───────────────────────────────────────────────────────
    public class State
    {
        public List<Device> Devices { get; set; } = new();
        public string Authenticator { get; set; } = "";       // TOTP secret, base32
        public long LastStep { get; set; }                    // a code works once
        public List<string> Recovery { get; set; } = new();   // hashes, each used once
        public bool Closed { get; set; }                      // true from the first recognised device on
        public bool TelegramStopped { get; set; }
        public string SignKey { get; set; } = "";             // Hestia's own key (PKCS8): the app knows it is really her
    }
    public class Device
    {
        public string Id { get; set; } = "";
        public string Name { get; set; } = "";
        public string Kind { get; set; } = "computer";        // phone | tablet | computer
        public string Client { get; set; } = "site";          // app | site
        public string Key { get; set; } = "";                 // public key (SPKI, base64) of the app
        public string Secret { get; set; } = "";              // hash of the site's secret
        public List<string> More { get; set; } = new();       // the same device at another address or in another browser
        public List<string> Names { get; set; } = new();      // ids of the lines joined to this one
        public bool Blocked { get; set; }
        public DateTime CreatedAt { get; set; }
        public List<Visit> Visits { get; set; } = new();      // newest first
    }
    public class Visit { public DateTime At { get; set; } public DateTime Until { get; set; } public bool Home { get; set; } }
    public class Request
    {
        public string Id = "", Claim = "", Number = "", Name = "", Kind = "", Client = "", Key = "", Was = "", Same = "", Word = "";
        public string[] Numbers = [];                         // the right one and two others, for the notice
        public bool NeedsCode;                                // approved, and now the code of the authenticator
        public int Wrong;                                     // wrong recovery codes of who is not approved
        public bool Home;
        public string Status = "pending";                     // pending | approved | refused
        public DateTime Until;
    }
    public record Asked(string RequestId, string Claim, string Number, int ExpiresInSeconds);

    // ── Reading ────────────────────────────────────────────────────────────
    /// <summary>From the first recognised device on, the home network alone is not enough.</summary>
    public bool Closed { get { lock (_lock) return _state.Closed; } }
    public bool TelegramStopped { get { lock (_lock) return _state.TelegramStopped; } }
    public bool HasAuthenticator { get { lock (_lock) return _state.Authenticator.Length > 0; } }
    public int RecoveryLeft { get { lock (_lock) return _state.Recovery.Count; } }
    public List<Device> Devices { get { lock (_lock) return JsonSerializer.Deserialize<List<Device>>(JsonSerializer.Serialize(_state.Devices))!; } }
    public List<Request> Pending { get { lock (_lock) { Clean(); return _pending.Values.Where(r => r.Status == "pending").ToList(); } } }

    // ── Being recognised by the app ────────────────────────────────────────
    private ECDsa? _own;
    private ECDsa Own()
    {
        lock (_lock)
        {
            if (_own is not null) return _own;
            var key = ECDsa.Create(ECCurve.NamedCurves.nistP256);
            if (_state.SignKey.Length > 0) key.ImportPkcs8PrivateKey(Convert.FromBase64String(_state.SignKey), out _);
            else { _state.SignKey = Convert.ToBase64String(key.ExportPkcs8PrivateKey()); Save(); }
            return _own = key;
        }
    }
    public string PublicKey { get { var own = Own(); lock (_lock) return Convert.ToBase64String(own.ExportSubjectPublicKeyInfo()); } }
    public Sealed Seal(object what)
    {
        var text = JsonSerializer.Serialize(what);
        var own = Own();
        lock (_lock) return new Sealed(text, Convert.ToBase64String(own.SignData(Encoding.UTF8.GetBytes(text), HashAlgorithmName.SHA256)));
    }

    // ── Entering ───────────────────────────────────────────────────────────
    /// <summary>The device of a site secret (<c>d.id.secret</c>) or of a one-use ticket; null = not recognised.</summary>
    public string? FromToken(string? token, bool home)
    {
        if (string.IsNullOrEmpty(token) || token.Length > 300) return null;
        lock (_lock)
        {
            if (token.StartsWith("t.") && _tickets.Remove(Hash(token), out var t))
                return t.Until >= _now() && Active(t.Device) is { } owner ? Seen(owner, home) : null;
            return OfSecret(token) is { } d ? Seen(d, home) : null;
        }
    }

    /// <summary>The site's secret opens now (nothing is written: it is no visit).</summary>
    public bool Opens(string? token) { lock (_lock) return token is { Length: > 0 and <= 300 } && OfSecret(token) is not null; }

    private Device? OfSecret(string token)
    {
        var parts = token.Split('.');
        if (parts.Length != 3 || parts[0] != "d" || Active(parts[1]) is not { } d) return null;
        var hash = Hash(parts[2]);
        return d.More.Prepend(d.Secret).Any(s => s.Length > 0 && Same(s, hash)) ? d : null;
    }

    /// <summary>The known, not blocked device with a key: asked before its request's body is read.</summary>
    public bool HasKey(string id) { lock (_lock) return Active(id) is { Key.Length: > 0 }; }

    /// <summary>A signed request of the app: right key, right moment, never seen before.</summary>
    public string? FromSignature(string id, string time, string nonce, string sign, string method, string path, byte[] bodyHash, bool home)
    {
        string key;
        lock (_lock) { if (Active(id) is not { Key.Length: > 0 } d) return null; key = d.Key; }
        if (nonce.Length is < 16 or > 64 || !long.TryParse(time, out var ms)) return null;
        var now = _now();
        var off = ms - new DateTimeOffset(now, TimeSpan.Zero).ToUnixTimeMilliseconds();
        if (Math.Abs((double)off) > ClockSlack.TotalMilliseconds) return null;
        try
        {
            using var ec = ECDsa.Create();
            ec.ImportSubjectPublicKeyInfo(Convert.FromBase64String(key), out _);
            if (!ec.VerifyData(Encoding.UTF8.GetBytes(SignedText(id, method, path, bodyHash, time, nonce)), Convert.FromBase64String(sign), HashAlgorithmName.SHA256))
                return null;
        }
        catch (Exception e) when (e is FormatException or CryptographicException) { return null; }
        // Remembered only after the signature is right: strangers cannot fill this list.
        if (_nonces.Count > MaxNonces / 2)
            foreach (var old in _nonces.Where(n => n.Value < now).Select(n => n.Key).ToList()) _nonces.TryRemove(old, out _);
        if (_nonces.Count >= MaxNonces || !_nonces.TryAdd(id + nonce, now + 2 * ClockSlack)) return null;
        lock (_lock) return Active(id) is { } device ? Seen(device, home) : null;
    }

    public static string SignedText(string id, string method, string path, byte[] bodyHash, string time, string nonce) =>
        string.Join('\n', "hestia-1", id, method.ToUpperInvariant(), path, Convert.ToHexStringLower(bodyHash), time, nonce);

    /// <summary>One entry in the next minute, for what cannot be signed (the chat's WebSocket).</summary>
    public string Ticket(string deviceId)
    {
        var ticket = "t." + Random();
        lock (_lock) { Clean(); _tickets[Hash(ticket)] = (deviceId, _now() + TicketLife); }
        return ticket;
    }

    // ── A new device ───────────────────────────────────────────────────────
    /// <summary>A device asks to enter; null = too many waiting, or a key that is not one. <paramref name="was"/> = the
    /// id it had before (it lost its secret): only a hint for who approves, it opens nothing.</summary>
    public Asked? Ask(string name, string kind, string client, string key, bool home, string was = "")
    {
        client = client == "app" ? "app" : "site";
        if (client == "app" && !IsKey(key)) return null;
        lock (_lock)
        {
            Clean();
            if (_pending.Count >= MaxPending) return null;
            string number;
            do number = RandomNumberGenerator.GetInt32(10, 100).ToString(); while (_pending.Values.Any(p => p.Number == number));
            var claim = Random();
            var before = _state.Devices.FirstOrDefault(d => client == "app" && d.Key == key) ?? _state.Devices.FirstOrDefault(d => was.Length > 0 && (d.Id == was || d.Names.Contains(was)));
            var r = new Request
            {
                Id = Random()[..16], Claim = Hash(claim), Number = number, Home = home, Client = client, Until = _now() + PendingLife,
                Word = Random()[..24], Numbers = Among(number), Name = Clip(name), Kind = kind is "phone" or "tablet" ? kind : "computer", Key = client == "app" ? key : "", Was = before?.Id ?? "",
            };
            _pending[r.Id] = r;
            _logger.LogInformation("event=device_asked client={Client} home={Home}", r.Client, home);
            return new Asked(r.Id, claim, number, (int)PendingLife.TotalSeconds);
        }
    }

    private static string[] Among(string number)
    {
        var all = new HashSet<string> { number };
        while (all.Count < 3) all.Add(RandomNumberGenerator.GetInt32(10, 100).ToString());
        var list = all.ToArray();
        RandomNumberGenerator.Shuffle<string>(list);
        return list;
    }

    /// <summary>What became of a request, only for who made it. The site's secret is handed over once.</summary>
    public (string Status, string Device, string Token)? Answer(string requestId, string claim)
    {
        lock (_lock)
        {
            Clean();
            if (!_pending.TryGetValue(requestId, out var r) || !Same(r.Claim, Hash(claim))) return null;
            if (r.Status == "pending") return (r.Status, "", "");
            if (r is { Status: "approved", NeedsCode: true }) return ("code", "", "");
            _pending.Remove(requestId);
            if (r.Status != "approved") return (r.Status, "", "");
            // Written in the list only now that the device takes it: a page closed meanwhile leaves no device of nobody.
            var (device, token) = Take(r);
            return (r.Status, device, token);
        }
    }

    public Request? Find(string requestId) { lock (_lock) { Clean(); return _pending.GetValueOrDefault(requestId); } }

    /// <summary>Lets it in, as a new device or as one already in the list (<paramref name="same"/>).</summary>
    public bool Approve(string requestId, string same = "", bool needsCode = false)
    {
        lock (_lock)
        {
            Clean();
            if (!_pending.TryGetValue(requestId, out var r) || r.Status != "pending") return false;
            if (same.Length > 0 && !CanBe(r).Any(d => d.Id == same)) return false;
            r.Same = same;
            r.NeedsCode = needsCode;
            r.Status = "approved";
            r.Until = _now() + PendingLife;
            return true;
        }
    }

    /// <summary>The code typed on the device that is entering. Approved: the authenticator's, the second step, or a recovery
    /// one. Not approved: only a recovery code lets it in alone; six digits could be guessed by who keeps trying, so
    /// they count only at home. Few tries for each request, and a stranger's do not use up the owner's.</summary>
    public bool Prove(string requestId, string code, bool home)
    {
        lock (_lock)
        {
            if (!_pending.TryGetValue(requestId, out var r) || r.Status == "refused") return false;
            var approved = r.Status == "approved";
            if (approved || home && r.Home)
            {
                if (!CheckCode(code)) return false;
            }
            else if (!_state.Recovery.Remove(Hash(Clean(code))))
            {
                if (++r.Wrong >= WrongRecovery) _pending.Remove(requestId);
                return false;
            }
            else Save();
            if (!approved) Approve(requestId, r.Was);
            r.NeedsCode = false;
            return true;
        }
    }
    private static string Clean(string? code) => new string((code ?? "").Where(char.IsLetterOrDigit).ToArray()).ToLowerInvariant();

    /// <summary>The devices of the list a request may be: same kind, the one it says it was first. The app of another
    /// browser is never one of them, it would push out the key of the first.</summary>
    public List<Device> CanBe(Request r)
    {
        lock (_lock)
            return _state.Devices.Where(d => d.Id == r.Was || d.Kind == r.Kind && !d.Blocked && (r.Client != "app" || d.Key.Length == 0))
                .OrderByDescending(d => d.Id == r.Was).ToList();
    }

    private (string, string) Take(Request r)
    {
        if (r.Same.Length == 0 || _state.Devices.FirstOrDefault(d => d.Id == r.Same) is not { } d) return Add(r.Name, r.Kind, r.Client, r.Key);
        var token = "";
        if (r.Client == "app") d.Key = r.Key;
        else { var secret = Random(); Keep(d, Hash(secret)); token = $"d.{d.Id}.{secret}"; }
        d.Blocked = false;
        Save();
        _logger.LogInformation("event=device_back client={Client}", LogText.Line(r.Client));
        return (d.Id, token);
    }

    /// <summary>One more secret for a device; the oldest leaves when they are too many.</summary>
    private static void Keep(Device d, string hash)
    {
        if (d.Secret.Length == 0) { d.Secret = hash; return; }
        d.More.Add(hash);
        if (d.More.Count > MaxSecrets - 1) { d.Secret = d.More[0]; d.More.RemoveAt(0); }
    }

    /// <summary>Two lines of the list are one device: the ways in of the first pass to the second.</summary>
    public bool Join(string id, string into)
    {
        lock (_lock)
        {
            if (id == into || Active(id) is not { } from || Active(into) is not { } to || from.Kind != to.Kind || from.Key.Length > 0) return false;
            // The browser keeps «d.<its id>.<secret>»: the old id goes on opening, as a name of the other one.
            to.Names.Add(from.Id);
            to.Names.AddRange(from.Names);
            foreach (var s in from.More.Prepend(from.Secret).Where(s => s.Length > 0)) to.More.Add(s);
            to.Visits = to.Visits.Concat(from.Visits).OrderByDescending(v => v.Until).Take(MaxVisits).ToList();
            _state.Devices.Remove(from);
            Save();
            return true;
        }
    }

    public bool Refuse(string requestId)
    {
        lock (_lock)
        {
            if (!_pending.TryGetValue(requestId, out var r) || r.Status != "pending") return false;
            r.Status = "refused";
            return true;
        }
    }

    /// <summary>The very first device, from the home network that still enters freely; null once the house is closed.</summary>
    public (string Device, string Token)? First(string name, string kind)
    {
        lock (_lock) return _state.Closed ? null : Add(Clip(name), kind is "phone" or "tablet" ? kind : "computer", "site", "");
    }

    private (string, string) Add(string name, string kind, string client, string key)
    {
        var d = new Device { Id = Random()[..16], Name = name, Kind = kind, Client = client, Key = key, CreatedAt = _now() };
        var token = "";
        if (client == "site") { var secret = Random(); d.Secret = Hash(secret); token = $"d.{d.Id}.{secret}"; }
        _state.Devices.Add(d);
        _state.Closed = true;
        Save();
        _logger.LogInformation("event=device_added client={Client} kind={Kind}", LogText.Line(client), LogText.Line(kind));
        return (d.Id, token);
    }

    // ── Changing ───────────────────────────────────────────────────────────
    public bool Rename(string id, string name) => Change(id, d => d.Name = Clip(name));
    public bool SetBlocked(string id, bool blocked) => Change(id, d => d.Blocked = blocked);
    public bool Remove(string id) { lock (_lock) { if (_state.Devices.RemoveAll(d => d.Id == id) == 0) return false; Save(); return true; } }
    public void BlockAllBut(string id) { lock (_lock) { foreach (var d in _state.Devices.Where(d => d.Id != id)) d.Blocked = true; Save(); } }
    public void StopTelegram(bool stop) { lock (_lock) { _state.TelegramStopped = stop; Save(); } }

    private bool Change(string id, Action<Device> how)
    {
        lock (_lock)
        {
            if (_state.Devices.FirstOrDefault(d => d.Id == id) is not { } found) return false;
            how(found);
            Save();
            return true;
        }
    }

    // ── Authenticator app (TOTP, RFC 6238) and recovery codes ──────────────
    public string NewAuthenticator() { lock (_lock) return _newSecret = Base32(RandomNumberGenerator.GetBytes(20)); }

    /// <summary>The first right code links the app and gives the recovery codes, shown once; null = wrong code.</summary>
    public List<string>? ConfirmAuthenticator(string code)
    {
        lock (_lock)
        {
            if (_newSecret.Length == 0 || TooManyWrong()) return null;
            var step = Step(_newSecret, code, 0);
            if (step == 0) { _wrong.Add(_now()); return null; }
            var codes = Enumerable.Range(0, 8).Select(_ => Convert.ToHexStringLower(RandomNumberGenerator.GetBytes(5))).ToList();
            (_state.Authenticator, _state.LastStep, _newSecret) = (_newSecret, step, "");
            _state.Recovery = codes.Select(Hash).ToList();
            Save();
            return codes.Select(c => c[..5] + "-" + c[5..]).ToList();
        }
    }

    /// <summary>A code of the authenticator, or a recovery code; each works once, five wrong ones stop for a while.</summary>
    public bool CheckCode(string? code)
    {
        var clean = Clean(code);
        lock (_lock)
        {
            if (clean.Length == 0 || TooManyWrong()) return false;
            if (_state.Authenticator.Length > 0 && Step(_state.Authenticator, clean, _state.LastStep) is > 0 and var step)
                _state.LastStep = step;
            else if (!_state.Recovery.Remove(Hash(clean))) { _wrong.Add(_now()); return false; }
            Save();
            return true;
        }
    }

    private bool TooManyWrong() { _wrong.RemoveAll(t => t < _now() - ClockSlack); return _wrong.Count >= WrongCodes; }

    private long Step(string secret, string code, long after)
    {
        var now = new DateTimeOffset(_now(), TimeSpan.Zero).ToUnixTimeSeconds() / 30;
        long found = 0;
        for (var s = now - 1; s <= now + 1; s++) if (s > after && Same(Code(secret, s), code)) found = s;
        return found;
    }

    public static string Code(string secret, long step)
    {
        var counter = BitConverter.GetBytes(step);
        if (BitConverter.IsLittleEndian) Array.Reverse(counter);
        var h = HMACSHA1.HashData(FromBase32(secret), counter);
        var o = h[^1] & 15;
        return ((((h[o] & 127) << 24) | (h[o + 1] << 16) | (h[o + 2] << 8) | h[o + 3]) % 1_000_000).ToString("D6");
    }

    private const string Letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
    private static string Base32(byte[] data)
    {
        var bits = string.Concat(data.Select(b => Convert.ToString(b, 2).PadLeft(8, '0')));
        return string.Concat(Enumerable.Range(0, bits.Length / 5).Select(i => Letters[Convert.ToInt32(bits.Substring(i * 5, 5), 2)]));
    }
    private static byte[] FromBase32(string text)
    {
        var bits = string.Concat(text.Select(c => Convert.ToString(Letters.IndexOf(c), 2).PadLeft(5, '0')));
        return Enumerable.Range(0, bits.Length / 8).Select(i => Convert.ToByte(bits.Substring(i * 8, 8), 2)).ToArray();
    }

    // ── Inside ─────────────────────────────────────────────────────────────
    private Device? Active(string id) => _state.Devices.FirstOrDefault(d => (d.Id == id || d.Names.Contains(id)) && !d.Blocked);

    /// <summary>One visit per place while the pauses stay under an hour; written at most every few minutes.</summary>
    private string Seen(Device d, bool home)
    {
        var now = _now();
        if (d.Visits.Count > 0 && d.Visits[0].Home == home && now - d.Visits[0].Until < TimeSpan.FromHours(1)) d.Visits[0].Until = now;
        else
        {
            d.Visits.Insert(0, new Visit { At = now, Until = now, Home = home });
            if (d.Visits.Count > MaxVisits) d.Visits.RemoveRange(MaxVisits, d.Visits.Count - MaxVisits);
        }
        if (now - _savedVisits > ClockSlack)
            try { Save(); } catch (IOException e) { _logger.LogWarning("[🔄] event=devices_visit_not_saved error={Error}", e.Message); }
        return d.Id;
    }

    private void Clean()
    {
        var now = _now();
        foreach (var id in _pending.Where(p => p.Value.Until < now).Select(p => p.Key).ToList()) _pending.Remove(id);
        foreach (var t in _tickets.Where(t => t.Value.Until < now).Select(t => t.Key).ToList()) _tickets.Remove(t);
    }

    /// <summary>Written aside and moved over: a power cut never leaves half a file.</summary>
    private void Save()
    {
        SafeFile.WriteAllText(_file, JsonSerializer.Serialize(_state), ownerOnly: true);
        _savedVisits = _now();
    }

    private static bool IsKey(string key)
    {
        try
        {
            using var ec = ECDsa.Create();
            ec.ImportSubjectPublicKeyInfo(Convert.FromBase64String(key), out _);
            return ec.KeySize == 256;
        }
        catch (Exception e) when (e is FormatException or CryptographicException) { return false; }
    }
    private static string Clip(string? s) { s = new string((s ?? "").Where(c => !char.IsControl(c)).ToArray()).Trim(); return s.Length > 60 ? s[..60] : s; }
    private static string Random() => Convert.ToHexStringLower(RandomNumberGenerator.GetBytes(32));
    private static string Hash(string s) => Convert.ToHexStringLower(SHA256.HashData(Encoding.UTF8.GetBytes(s)));
    private static bool Same(string a, string b) => CryptographicOperations.FixedTimeEquals(Encoding.UTF8.GetBytes(a), Encoding.UTF8.GetBytes(b));
}

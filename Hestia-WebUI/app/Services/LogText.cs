namespace Hestia.WebUI.Services;

/// <summary>Text that came from a request, as it may be written in the log: always one line, so nobody can add
/// a false log line by sending a line break.</summary>
public static class LogText
{
    public static string Line(string? text) => (text ?? "").Replace("\r", " ").Replace("\n", " ");
}

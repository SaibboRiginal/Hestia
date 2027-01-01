namespace Hestia.WebUI.Services;

using System.Text;

/// <summary>The files of the site opened with two clicks on Windows (docs/work/2027-01-01-everything-from-the-page):
/// trust the address of home, link this computer.</summary>
public static class WindowsFile
{
    public static byte[] Bytes(string text) => new UTF8Encoding(false).GetBytes(text);

    public static string Of(IEnumerable<string> lines)
        => string.Join("\r\n", new[] { "@echo off", "chcp 65001 >nul", "setlocal" }.Concat(lines)) + "\r\n";

    /// <summary>A text inside a .cmd: nothing in a translation can become a command.</summary>
    public static string Say(string english) => string.Concat(Texts.Tr(english).Where(c => !"&|<>^%\"!()\r\n".Contains(c)));

    /// <summary>The certificate of home inside the file; Windows itself asks «Yes». RESULT = 0 when it is trusted.</summary>
    public static IEnumerable<string> Trust(HomeCertificate home)
        => new[] { "set \"CERT=%TEMP%\\hestia-home.crt\"", "(" }
            .Concat(new[] { "-----BEGIN CERTIFICATE-----" }
                .Concat(Convert.ToBase64String(home.Root, Base64FormattingOptions.InsertLineBreaks).Split("\r\n"))
                .Append("-----END CERTIFICATE-----").Select(l => $"echo {l}"))
            .Concat(new[]
            {
                ") > \"%CERT%\"",
                $"echo {Say("Windows now asks whether to trust the address of Hestia: press Yes.")}",
                "certutil -user -f -addstore Root \"%CERT%\" >nul",
                "set \"RESULT=%ERRORLEVEL%\"",
                "del \"%CERT%\" >nul 2>&1",
            });
}

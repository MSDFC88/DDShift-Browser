// DD Shift.exe - Native Windows x64 launcher for the packaged control panel.
// C# version of launcher.cpp (built with the .NET Framework csc.exe, no MSVC needed).
using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;

static class Launcher
{
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern int MessageBoxW(IntPtr hWnd, string text, string caption, uint type);

    static void Fail(string message)
    {
        MessageBoxW(IntPtr.Zero, message, "DD Shift", 0x00000010);
    }

    static string Quote(string arg)
    {
        if (arg.Length > 0 && arg.IndexOfAny(new[] { ' ', '\t', '"' }) < 0) return arg;
        var sb = new StringBuilder("\"");
        int backslashes = 0;
        foreach (char c in arg)
        {
            if (c == '\\') { backslashes++; continue; }
            if (c == '"')
            {
                sb.Append('\\', backslashes * 2 + 1);
                sb.Append('"');
            }
            else
            {
                sb.Append('\\', backslashes);
                sb.Append(c);
            }
            backslashes = 0;
        }
        sb.Append('\\', backslashes * 2);
        sb.Append('"');
        return sb.ToString();
    }

    static int RunHidden(string file, string arguments, int timeoutMs)
    {
        var psi = new ProcessStartInfo(file, arguments)
        {
            UseShellExecute = false,
            CreateNoWindow = true,
            WindowStyle = ProcessWindowStyle.Hidden,
        };
        using (var p = Process.Start(psi))
        {
            if (p == null) return 1;
            if (!p.WaitForExit(timeoutMs)) return 1;
            return p.ExitCode;
        }
    }

    // Chromium's AppContainer sandbox needs read/execute access to Browser\, but a
    // portable folder extracted from a ZIP only grants the current user. Run icacls
    // once on first launch and cache a hidden sentinel so subsequent launches are
    // instantaneous.
    static void GrantSandboxAccessOnce(string root)
    {
        string sentinel = Path.Combine(root, "Browser", ".ddshift-acl-ok");
        if (File.Exists(sentinel)) return;
        try
        {
            string icacls = Path.Combine(Environment.SystemDirectory, "icacls.exe");
            int code = RunHidden(icacls, "\"" + Path.Combine(root, "Browser") + "\" /grant *S-1-15-2-1:(OI)(CI)RX /T /Q", 30000);
            if (code == 0)
            {
                File.WriteAllText(sentinel, "ok\n");
                File.SetAttributes(sentinel, FileAttributes.Hidden);
            }
        }
        catch { }
    }

    [STAThread]
    static int Main(string[] args)
    {
        string exe = System.Reflection.Assembly.GetExecutingAssembly().Location;
        if (string.IsNullOrEmpty(exe) || !File.Exists(exe))
        {
            Fail("Cannot locate DD Shift.exe. Move the whole folder, not just the executable.");
            return 1;
        }
        string root = Path.GetDirectoryName(exe);
        try { Directory.SetCurrentDirectory(root); }
        catch { Fail("Cannot enter the DD Shift folder."); return 1; }

        string chromium = Path.Combine(root, @"Browser\chrome.exe");
        string pythonw = Path.Combine(root, @"python\pythonw.exe");
        string script = Path.Combine(root, @"chromium\open_panel.py");

        if (!File.Exists(chromium)) { Fail(@"Browser\chrome.exe is missing. Extract the complete DD Shift archive."); return 1; }
        if (!File.Exists(script)) { Fail(@"chromium\open_panel.py is missing. Extract the complete DD Shift archive."); return 1; }
        if (!File.Exists(pythonw)) { Fail(@"python\pythonw.exe is missing. Extract the complete DD Shift archive."); return 1; }

        if (string.IsNullOrEmpty(Environment.GetEnvironmentVariable("DDSHIFT_CHROMIUM_BINARY")))
            Environment.SetEnvironmentVariable("DDSHIFT_CHROMIUM_BINARY", chromium);
        if (string.IsNullOrEmpty(Environment.GetEnvironmentVariable("DDSHIFT_DATA_DIR")))
        {
            // A custom data location chosen in 设置 → 数据与备份 wins over the defaults.
            string dataDir = null;
            try
            {
                string pointer = Path.Combine(root, "data-location.txt");
                if (File.Exists(pointer))
                {
                    string custom = File.ReadAllText(pointer).Trim();
                    if (custom.Length > 0 && Directory.Exists(custom)) dataDir = custom;
                }
            }
            catch { }
            if (dataDir == null)
            {
                // Upgrading from the old "DDShift" install folder: reuse its data so windows/proxies/license carry over.
                dataDir = Path.Combine(root, "data");
                if (!File.Exists(Path.Combine(dataDir, "ddshift.db")))
                {
                    string legacy = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "DDShift", "data");
                    if (File.Exists(Path.Combine(legacy, "ddshift.db"))) dataDir = legacy;
                }
            }
            Environment.SetEnvironmentVariable("DDSHIFT_DATA_DIR", dataDir);
        }
        if (string.IsNullOrEmpty(Environment.GetEnvironmentVariable("DDSHIFT_ROOT")))
            Environment.SetEnvironmentVariable("DDSHIFT_ROOT", root);

        GrantSandboxAccessOnce(root);

        var cmd = new StringBuilder();
        cmd.Append('"').Append(script).Append("\" --show-errors");
        foreach (string a in args) cmd.Append(' ').Append(Quote(a));

        try
        {
            var psi = new ProcessStartInfo(pythonw, cmd.ToString())
            {
                UseShellExecute = false,
                CreateNoWindow = true,
                WorkingDirectory = root,
            };
            Process.Start(psi);
        }
        catch (Exception ex)
        {
            Fail("Could not start the control panel (" + ex.Message + ").");
            return 1;
        }
        return 0;
    }
}

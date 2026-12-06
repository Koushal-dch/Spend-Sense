using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Forms;

internal static class Launcher
{
    [DllImport("user32.dll")]
    private static extern IntPtr GetForegroundWindow();

    private sealed class WindowHandle : IWin32Window
    {
        public IntPtr Handle { get; private set; }
        public WindowHandle(IntPtr handle) { Handle = handle; }
    }

    [STAThread]
    private static int Main(string[] args)
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        if (args.Length == 2 && args[0] == "--pick")
        {
            try { return Pick(args[1]); }
            catch (Exception) { return 2; }
        }
        string folder = AppDomain.CurrentDomain.BaseDirectory;
        string python = Path.Combine(folder, "runtime", "pythonw.exe");
        string script = Path.Combine(folder, "desktop.py");
        if (!File.Exists(python) || !File.Exists(script))
        {
            MessageBox.Show("Extract the complete SpendSense folder before opening the app.",
                            "SpendSense", MessageBoxButtons.OK, MessageBoxIcon.Information);
            return 1;
        }
        try
        {
            var start = new ProcessStartInfo(python);
            start.WorkingDirectory = folder;
            start.UseShellExecute = false;
            start.CreateNoWindow = true;
            start.Arguments = Quote(script) + " --launcher " + Quote(Application.ExecutablePath);
            using (Process worker = Process.Start(start))
            {
                return worker == null ? 1 : 0;
            }
        }
        catch (Exception)
        {
            MessageBox.Show("Windows could not start SpendSense. Try extracting the release again.",
                            "SpendSense", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }

    private static string Quote(string text)
    {
        return "\"" + text + "\"";
    }

    private static int Pick(string kind)
    {
        FileDialog dialog;
        switch (kind)
        {
            case "open-circle":
                dialog = new OpenFileDialog { Title = "Choose a shared Circle file",
                    Filter = "SpendSense Circle (*.json)|*.json" };
                break;
            case "open-settings":
                dialog = new OpenFileDialog { Title = "Choose settings.json in your old data folder",
                    Filter = "SpendSense settings (settings.json)|settings.json", FileName = "settings.json" };
                break;
            case "open-backup":
                dialog = new OpenFileDialog { Title = "Choose a SpendSense backup",
                    Filter = "SpendSense backup (*.zip)|*.zip" };
                break;
            case "save-backup":
                dialog = new SaveFileDialog { Title = "Export SpendSense backup",
                    Filter = "SpendSense backup (*.zip)|*.zip", DefaultExt = "zip",
                    FileName = "SpendSense-backup.zip", OverwritePrompt = true };
                break;
            case "save-report":
                dialog = new SaveFileDialog { Title = "Export SpendSense report",
                    Filter = "CSV report (*.csv)|*.csv|Text report (*.txt)|*.txt",
                    FileName = "SpendSense-report", OverwritePrompt = true };
                break;
            default:
                return 2;
        }
        using (dialog)
        {
            dialog.AddExtension = true;
            dialog.RestoreDirectory = true;
            dialog.CheckPathExists = true;
            var owner = new WindowHandle(GetForegroundWindow());
            if (dialog.ShowDialog(owner) != DialogResult.OK) return 1;
            using (var output = new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false)))
            {
                output.Write(dialog.FileName);
            }
            return 0;
        }
    }
}


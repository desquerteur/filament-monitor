// Windowed bootstrap: report even a broken Python runtime or a stalled first import.
using System;
using System.Diagnostics;
using System.IO;
using System.Threading;
using System.Runtime.InteropServices;

class Launcher {
    [DllImport("user32.dll", CharSet=CharSet.Unicode)]
    static extern int MessageBox(IntPtr hwnd, string text, string title, int flags);
    [DllImport("user32.dll")]
    static extern bool AllowSetForegroundWindow(int processId);

    static bool Active(string name) {
        EventWaitHandle gate;
        if (!EventWaitHandle.TryOpenExisting(name, out gate)) return false;
        gate.Dispose();
        return true;
    }

    // Keep the page identity across the one supervised backend restart.
    static readonly string WindowId = Guid.NewGuid().ToString("N").Substring(0, 24);

    static string Start(bool recovery) {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        string signal = @"Local\Temperatursensor.Ready." + Guid.NewGuid().ToString("N");
        using (var launch = new EventWaitHandle(false, EventResetMode.ManualReset,
                                                @"Local\Temperatursensor.Starting.v1"))
        using (var ready = new EventWaitHandle(false, EventResetMode.ManualReset, signal)) {
            if (Active(@"Local\Temperatursensor.Setup.v1") || Active(@"Local\Temperatursensor.Updating.v1"))
                return "Update läuft. Bitte nach der Installation erneut öffnen.\n" +
                       "An update is in progress. Please open again after installation.";
            var info = new ProcessStartInfo(Path.Combine(root, @"runtime\pythonw.exe"),
                                            "-E -S -B -m filament_monitor.desktop") {
                WorkingDirectory = root, UseShellExecute = false
            };
            info.EnvironmentVariables["TEMPERATURSENSOR_READY"] = signal;
            info.EnvironmentVariables["TEMPERATURSENSOR_WINDOW"] = WindowId;
            if (recovery) info.EnvironmentVariables["TEMPERATURSENSOR_RECOVERED"] = "1";
            using (var app = Process.Start(info)) {
                AllowSetForegroundWindow(app.Id);
                var timer = Stopwatch.StartNew();
                while (timer.ElapsedMilliseconds < 32000) {
                    if (ready.WaitOne(150)) {
                        // Only supervise this child, never a service or startup job.
                        // Release the setup interlock as soon as the window is ready.
                        launch.Dispose();
                        app.WaitForExit();
                        if (app.ExitCode != 0 && !recovery) {
                            Thread.Sleep(600);
                            return Start(true);
                        }
                        return null;
                    }
                    if (app.HasExited) {
                        if (ready.WaitOne(0)) return null;
                        throw new InvalidOperationException();
                    }
                }
                return "Der Start dauert länger. Bitte kurz warten und erneut öffnen.\n" +
                       "Startup is taking longer than expected. Wait briefly and try opening again.";
            }
        }
    }

    [STAThread]
    static void Main() {
        string error;
        try { error = Start(false); }
        catch (Exception) {
            error = "Programmstart fehlgeschlagen. Bitte Temperatursensor neu installieren. Messdaten bleiben erhalten.\n" +
                    "Could not start Temperatursensor. Reinstall the app; your readings are kept.";
        }
        if (error != null) MessageBox(IntPtr.Zero, error + "\n\n" + @"%LOCALAPPDATA%\FilamentMonitor\diagnostics.log", "Temperatursensor", 0x50030);
    }
}

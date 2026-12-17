// Standalone .NET Framework helper. No network, command interpreter or elevation.
using System;
using System.IO;
using System.Text;
using System.Diagnostics;
using System.Security.Cryptography;
using System.Text.RegularExpressions;
using Microsoft.Win32;

class Update {
    const string PublicKey = "RUNTMSAAAAD5svfZZ3Tk4gbo2vXLMFWhxpFDRXz/vqEQ437RPGxEc7hHyx5dJ54XO4E2LSn3sA5aUEC4xoMtYXPimjSgaTM1";
    const string Registration = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\EpicNori.FreeTecMonitor";

    static string Installed() {
        using (var key = Registry.CurrentUser.OpenSubKey(Registration))
            return (string)key.GetValue("DisplayVersion");
    }

    static int Run(string[] args) {
        if (args.Length != 2 && args.Length != 3) return 1;
        string version = args[0];
        if (!Regex.IsMatch(version, @"\A[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}\z")) return 1;
        string name = "Temperatursensor-" + version + "-x64-Setup.exe";
        string path = Path.Combine(Path.GetFullPath(args[1]), name);
        // Keep the verified file locked against both modification and replacement.
        using (var file = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read))
        using (var hash = SHA256.Create())
        using (var key = CngKey.Import(Convert.FromBase64String(PublicKey), CngKeyBlobFormat.EccPublicBlob))
        using (var verifier = new ECDsaCng(key)) {
            if (file.Length < 1 || file.Length > 67108864 || new FileInfo(path + ".sig").Length != 64) return 2;
            string digest = BitConverter.ToString(hash.ComputeHash(file)).Replace("-", "").ToLowerInvariant();
            byte[] message = Encoding.ASCII.GetBytes(name + "\n" + digest);
            if (!verifier.VerifyHash(hash.ComputeHash(message), File.ReadAllBytes(path + ".sig"))) return 2;
            if (args.Length == 2) return 0; // Staging check only.
            try {
                using (var parent = Process.GetProcessById(int.Parse(args[2]))) {
                    if (!parent.WaitForExit(30000)) return 3;
                }
            } catch (ArgumentException) { /* Already exited. */ }
            if (new Version(version) <= new Version(Installed())) return 4;
            using (var setup = Process.Start(new ProcessStartInfo(path, "/S") {
                WorkingDirectory = Environment.SystemDirectory, UseShellExecute = false
            })) {
                if (!setup.WaitForExit(180000) || setup.ExitCode != 0 || Installed() != version) return 5;
            }
        }
        try {
            File.Delete(path + ".sig");
            File.Delete(path);
        } catch (IOException) { /* Cleanup is not an installation failure. */ }
        return 0;
    }

    static int Main(string[] args) {
        int result = 1;
        try {
            using (var gate = args.Length == 3 ? new System.Threading.EventWaitHandle(
                    false, System.Threading.EventResetMode.ManualReset,
                    @"Local\Temperatursensor.Updating.v1") : null) {
                result = Run(args);
            }
        } catch (Exception) { /* Fail closed. */ }
        // The launcher refuses to start while the update gate is held.
        // Never take a launch path or command from downloaded metadata.
        if (args.Length == 3 && result == 0) {
            try {
                string root = Path.Combine(Environment.GetFolderPath(
                    Environment.SpecialFolder.LocalApplicationData), @"Programs\FreeTec Monitor");
                using (Process.Start(new ProcessStartInfo(Path.Combine(root, "Temperatursensor.exe")) {
                    WorkingDirectory = root, UseShellExecute = false
                })) { }
            } catch (Exception) {
                System.Windows.Forms.MessageBox.Show(
                    "Update installiert. Bitte Temperatursensor erneut öffnen.\n" +
                    "Update installed. Please reopen Temperatursensor.", "Temperatursensor");
                return 6;
            }
        }
        if (args.Length == 3 && result != 0) {
            System.Windows.Forms.MessageBox.Show(
                "Update fehlgeschlagen. Bitte die aktuelle Version manuell installieren.\n" +
                "Update failed. Please install the latest version manually.", "Temperatursensor");
        }
        return result;
    }
}

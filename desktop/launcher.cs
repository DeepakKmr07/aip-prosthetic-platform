using System;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Threading;
using System.Windows.Forms;

namespace AiPClinicalStudioLauncher
{
    internal static class Program
    {
        private static int FindFreeTcpPort(int preferredPort)
        {
            try
            {
                TcpListener probe = new TcpListener(IPAddress.Loopback, preferredPort);
                probe.Start();
                probe.Stop();
                return preferredPort;
            }
            catch
            {
                TcpListener fallback = new TcpListener(IPAddress.Loopback, 0);
                fallback.Start();
                int port = ((IPEndPoint)fallback.LocalEndpoint).Port;
                fallback.Stop();
                return port;
            }
        }

        private static string ResolvePythonExe(string appRoot)
        {
            string venvPython = Path.Combine(appRoot, ".venv", "Scripts", "python.exe");
            if (File.Exists(venvPython)) return venvPython;

            string backendVenv = Path.Combine(appRoot, "backend", ".venv", "Scripts", "python.exe");
            if (File.Exists(backendVenv)) return backendVenv;

            return "python.exe";
        }

        private static string ResolveBrowserExe()
        {
            string[] candidates = new string[]
            {
                @"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                @"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
                @"C:\Program Files\Google\Chrome\Application\chrome.exe",
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), @"Google\Chrome\Application\chrome.exe")
            };

            for (int i = 0; i < candidates.Length; i++)
            {
                if (File.Exists(candidates[i])) return candidates[i];
            }
            return null;
        }

        private static bool WaitForHealth(string healthUrl, Process serverProc, int timeoutMs)
        {
            Stopwatch sw = Stopwatch.StartNew();
            while (sw.ElapsedMilliseconds < timeoutMs)
            {
                if (serverProc.HasExited) return false;
                try
                {
                    HttpWebRequest req = (HttpWebRequest)WebRequest.Create(healthUrl);
                    req.Timeout = 1000;
                    req.Method = "GET";
                    using (HttpWebResponse resp = (HttpWebResponse)req.GetResponse())
                    {
                        if (resp.StatusCode == HttpStatusCode.OK)
                        {
                            return true;
                        }
                    }
                }
                catch
                {
                    Thread.Sleep(250);
                }
            }
            return false;
        }

        private static void KillProcessSafe(Process proc)
        {
            if (proc == null) return;
            try
            {
                if (!proc.HasExited)
                {
                    proc.Kill();
                    proc.WaitForExit(3000);
                }
            }
            catch
            {
            }
        }

        [STAThread]
        private static int Main(string[] args)
        {
            string appRoot = AppDomain.CurrentDomain.BaseDirectory.TrimEnd(Path.DirectorySeparatorChar);
            string backendDir = Path.Combine(appRoot, "backend");
            if (!Directory.Exists(backendDir))
            {
                MessageBox.Show(
                    "AiP backend directory not found next to launcher:\n" + backendDir,
                    "AiP Clinical Studio",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error);
                return 1;
            }

            string localDataRoot = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "AiP Clinical Studio");
            string dataDir = Path.Combine(localDataRoot, "data");
            string logsDir = Path.Combine(localDataRoot, "logs");
            string profileDir = Path.Combine(localDataRoot, "webview-profile");
            Directory.CreateDirectory(dataDir);
            Directory.CreateDirectory(logsDir);
            Directory.CreateDirectory(profileDir);

            int port = FindFreeTcpPort(8765);
            string pythonExe = ResolvePythonExe(appRoot);
            string serverLogPath = Path.Combine(logsDir, "server.log");

            ProcessStartInfo serverPsi = new ProcessStartInfo();
            serverPsi.FileName = pythonExe;
            serverPsi.Arguments = string.Format("-m uvicorn app.main:app --host 127.0.0.1 --port {0}", port);
            serverPsi.WorkingDirectory = backendDir;
            serverPsi.UseShellExecute = false;
            serverPsi.CreateNoWindow = true;
            serverPsi.RedirectStandardOutput = true;
            serverPsi.RedirectStandardError = true;
            serverPsi.EnvironmentVariables["AIP_DATA_DIR"] = dataDir;
            serverPsi.EnvironmentVariables["AIP_CORS_ORIGINS"] = string.Format("http://127.0.0.1:{0},http://localhost:{0}", port);

            Process serverProc = new Process();
            serverProc.StartInfo = serverPsi;

            StreamWriter logWriter = null;
            try
            {
                logWriter = new StreamWriter(serverLogPath, false);
                serverProc.OutputDataReceived += delegate(object sender, DataReceivedEventArgs e)
                {
                    if (e.Data != null)
                    {
                        try { logWriter.WriteLine(e.Data); logWriter.Flush(); } catch { }
                    }
                };
                serverProc.ErrorDataReceived += delegate(object sender, DataReceivedEventArgs e)
                {
                    if (e.Data != null)
                    {
                        try { logWriter.WriteLine(e.Data); logWriter.Flush(); } catch { }
                    }
                };

                serverProc.Start();
                serverProc.BeginOutputReadLine();
                serverProc.BeginErrorReadLine();
            }
            catch (Exception ex)
            {
                if (logWriter != null) logWriter.Dispose();
                MessageBox.Show(
                    "Unable to start AiP Python clinical engine:\n" + ex.Message +
                    "\n\nVerify Python runtime and requirements are installed cleanly.",
                    "AiP Clinical Studio",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error);
                return 1;
            }

            string baseUrl = string.Format("http://127.0.0.1:{0}/", port);
            bool healthy = WaitForHealth(baseUrl + "api/health", serverProc, 25000);
            if (!healthy)
            {
                KillProcessSafe(serverProc);
                if (logWriter != null) logWriter.Dispose();
                MessageBox.Show(
                    "AiP Clinical Studio backend failed to respond on port " + port +
                    ".\n\nCheck log file:\n" + serverLogPath,
                    "AiP Clinical Studio",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error);
                return 1;
            }

            string browserExe = ResolveBrowserExe();
            if (!string.IsNullOrEmpty(browserExe))
            {
                ProcessStartInfo uiPsi = new ProcessStartInfo();
                uiPsi.FileName = browserExe;
                uiPsi.Arguments = string.Format(
                    "\"--app={0}\" \"--user-data-dir={1}\" \"--window-size=1440,920\" --no-first-run --disable-features=TranslateUI",
                    baseUrl,
                    profileDir);
                uiPsi.UseShellExecute = false;

                using (Process uiProc = Process.Start(uiPsi))
                {
                    if (uiProc != null)
                    {
                        uiProc.WaitForExit();
                    }
                }
                KillProcessSafe(serverProc);
            }
            else
            {
                Process.Start(new ProcessStartInfo(baseUrl) { UseShellExecute = true });
                MessageBox.Show(
                    "AiP Clinical Studio is running at " + baseUrl +
                    "\n\nClick OK when finished to stop the local workstation server.",
                    "AiP Clinical Studio",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Information);
                KillProcessSafe(serverProc);
            }

            if (logWriter != null) logWriter.Dispose();
            return 0;
        }
    }
}

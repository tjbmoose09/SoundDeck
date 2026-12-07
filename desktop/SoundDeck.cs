using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net.Http;
using System.Reflection;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

[assembly: AssemblyTitle("SoundDeck")]
[assembly: AssemblyProduct("SoundDeck")]
[assembly: AssemblyDescription("SoundDeck Windows audio controller")]

internal sealed class SoundDeckWindow : Form
{
    private static readonly Uri Dashboard = new Uri("http://127.0.0.1:8765/");
    private readonly WebView2 web = new WebView2 { Dock = DockStyle.Fill, Visible = false };
    private readonly HttpClient http = new HttpClient(new HttpClientHandler { UseProxy = false });
    private readonly Label status = new Label { AutoSize = true, ForeColor = Color.WhiteSmoke };
    private readonly Button retry = new Button { Text = "Try again", AutoSize = true, Visible = false };
    private readonly FlowLayoutPanel loading = new FlowLayoutPanel
    {
        Dock = DockStyle.Fill, FlowDirection = FlowDirection.TopDown, Padding = new Padding(24)
    };
    private bool initializing;

    private SoundDeckWindow()
    {
        Text = "SoundDeck";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        BackColor = Color.FromArgb(17, 20, 22);
        ClientSize = new Size(1040, 790);
        MinimumSize = new Size(385, 490);
        StartPosition = FormStartPosition.CenterScreen;
        http.Timeout = TimeSpan.FromSeconds(1);
        status.Font = new Font("Segoe UI", 12);
        status.Text = "Opening SoundDeck…";
        retry.Margin = new Padding(0, 12, 0, 0);
        retry.Click += async (sender, args) => await OpenDashboard();
        loading.Controls.Add(status);
        loading.Controls.Add(retry);
        Controls.Add(web);
        Controls.Add(loading);
        Shown += async (sender, args) => await OpenDashboard();
        FormClosed += (sender, args) => http.Dispose();
    }

    private async Task<bool> IsServerReady()
    {
        try
        {
            using (var request = new HttpRequestMessage(HttpMethod.Get, new Uri(Dashboard, "/manifest.webmanifest")))
            {
                request.Headers.Add("X-SoundDeck", "1");
                using (var response = await http.SendAsync(request))
                    return response.IsSuccessStatusCode &&
                        (await response.Content.ReadAsStringAsync()).Contains("\"SoundDeck\"");
            }
        }
        catch (HttpRequestException) { return false; }
        catch (TaskCanceledException) { return false; }
    }

    private static void StartServer()
    {
        var executable = Path.Combine(Environment.SystemDirectory, "schtasks.exe");
        using (var task = Process.Start(new ProcessStartInfo(executable, "/Run /TN SoundDeck")
        {
            UseShellExecute = false, CreateNoWindow = true
        })) {
            if (task.WaitForExit(1500) && task.ExitCode == 0) return;
        }
        string root = Path.GetFullPath(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, ".."));
        string python = Path.Combine(root, @"venv\Scripts\pythonw.exe");
        if (File.Exists(python))
            using (Process.Start(new ProcessStartInfo(python, "-B \"" + Path.Combine(root, "launch.pyw") + "\"")
            { UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = root })) { }
    }

    private async Task OpenDashboard()
    {
        if (initializing) return;
        initializing = true;
        retry.Visible = false;
        status.Text = "Opening SoundDeck…";
        try
        {
            if (!await IsServerReady())
            {
                status.Text = "Starting SoundDeck’s audio service…";
                StartServer();
                bool ready = false;
                for (int attempt = 0; attempt < 60 && !ready; attempt++)
                {
                    await Task.Delay(350);
                    if (IsDisposed) return;
                    ready = await IsServerReady();
                }
                if (!ready) throw new InvalidOperationException("The SoundDeck startup task did not respond.");
            }

            if (IsDisposed) return;
            if (web.CoreWebView2 == null)
            {
                string data = Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                    "SoundDeck", "DesktopProfile");
                var environment = await CoreWebView2Environment.CreateAsync(null, data);
                if (IsDisposed) return;
                await web.EnsureCoreWebView2Async(environment);
                web.CoreWebView2.NavigationStarting += (sender, args) =>
                {
                    Uri target;
                    args.Cancel = !Uri.TryCreate(args.Uri, UriKind.Absolute, out target)
                        || target.GetLeftPart(UriPartial.Authority) != Dashboard.GetLeftPart(UriPartial.Authority);
                };
                web.CoreWebView2.NewWindowRequested += (sender, args) =>
                {
                    args.Handled = true;
                    if (args.IsUserInitiated && System.Text.RegularExpressions.Regex.IsMatch(args.Uri,
                        @"\Ahttps://www\.youtube\.com/watch\?v=[A-Za-z0-9_-]{11}(&t=[0-9]+s)?\z"))
                        Process.Start(new ProcessStartInfo(args.Uri) { UseShellExecute = true });
                };
                web.CoreWebView2.NavigationCompleted += (sender, args) =>
                {
                    if (args.IsSuccess) { loading.Visible = false; web.Visible = true; }
                    else ShowError("The dashboard could not load. Try again.");
                };
            }
            web.CoreWebView2.Navigate(Dashboard.AbsoluteUri);
        }
        catch (Exception error)
        {
            if (!IsDisposed) ShowError(error.Message);
        }
        finally { initializing = false; }
    }

    private void ShowError(string detail)
    {
        web.Visible = false;
        loading.Visible = true;
        status.Text = "SoundDeck could not open.\r\n" + detail;
        retry.Visible = true;
    }

    [STAThread]
    private static void Main()
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new SoundDeckWindow());
    }
}

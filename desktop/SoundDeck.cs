using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Globalization;
using System.IO;
using System.Net.Http;
using System.Reflection;
using System.Text.RegularExpressions;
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
    private CoreWebView2Environment environment;
    private readonly Dictionary<string, WidgetWindow> widgets = new Dictionary<string, WidgetWindow>();
    // Keep just the last closed view briefly for quick off/on toggles.
    private WidgetWindow parked;
    private string parkedId;
    private readonly Timer recycle = new Timer { Interval = 12000 };
    private static readonly Regex WidgetId = new Regex("^[a-z0-9]{4,16}$");

    private readonly NotifyIcon tray = new NotifyIcon();
    private readonly ContextMenuStrip menu = new ContextMenuStrip();
    private readonly ToolStripMenuItem widgetMenu = new ToolStripMenuItem("Floating widgets");
    private readonly List<KeyValuePair<string, string>> desk = new List<KeyValuePair<string, string>>();
    private bool exiting;
    private bool startHidden;

    private SoundDeckWindow(bool startInTray)
    {
        startHidden = startInTray;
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
        SetupTray();
        recycle.Tick += (sender, args) => ReleaseParked();
        if (startHidden) { ShowInTaskbar = false; WindowState = FormWindowState.Minimized; }
        Shown += async (sender, args) =>
        {
            if (startHidden) HideDashboard();
            await OpenDashboard();
        };
        FormClosing += (sender, args) =>
        {
            if (!exiting && args.CloseReason == CloseReason.UserClosing)
            {
                args.Cancel = true;
                HideDashboard();
            }
        };
        FormClosed += (sender, args) =>
        {
            exiting = true;
            tray.Visible = false;
            tray.Dispose();
            menu.Dispose();
            ReleaseParked();
            recycle.Dispose();
            foreach (var widget in new List<WidgetWindow>(widgets.Values)) widget.Close();
            http.Dispose();
        };
    }

    private void HideDashboard()
    {
        Hide();
        // Stop dashboard polling while its independent widget windows remain live.
        web.Visible = false;
        SendToDesk("idle");
    }

    private void RestoreDashboard()
    {
        if (exiting || IsDisposed) return;
        startHidden = false;
        if (!ShowInTaskbar) ShowInTaskbar = true;
        if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Normal;
        Show();
        web.Visible = !loading.Visible;
        SendToDesk("active");
        Activate();
    }

    private void SendToDesk(string command)
    {
        if (!exiting && web.CoreWebView2 != null)
            web.CoreWebView2.PostWebMessageAsString(command);
    }

    private void SetupTray()
    {
        tray.Icon = Icon;
        tray.Text = "SoundDeck";
        tray.MouseClick += (sender, e) => { if (e.Button == MouseButtons.Left) RestoreDashboard(); };
        menu.Items.Add("Open SoundDeck", null, (sender, e) => RestoreDashboard());
        var hide = menu.Items.Add("Hide dashboard", null, (sender, e) => HideDashboard());
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add(widgetMenu);
        var manage = menu.Items.Add("Manage widgets", null, (sender, e) =>
        {
            RestoreDashboard();
            SendToDesk("manage");
        });
        var close = menu.Items.Add("Close floating widgets", null, (sender, e) => SendToDesk("closeall"));
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add("Exit SoundDeck desktop", null, (sender, e) => { exiting = true; Close(); });
        menu.Opening += (sender, e) =>
        {
            hide.Enabled = Visible;
            manage.Enabled = web.CoreWebView2 != null && !initializing;
            close.Enabled = widgets.Count > 0;
            widgetMenu.Enabled = desk.Count > 0;
            while (widgetMenu.DropDownItems.Count > 0) widgetMenu.DropDownItems[0].Dispose();
            foreach (var pair in desk)
            {
                string id = pair.Key;
                var item = new ToolStripMenuItem(pair.Value.Replace("&", "&&"));
                item.Checked = widgets.ContainsKey(id);
                item.Click += (s, a) => SendToDesk((widgets.ContainsKey(id) ? "unfloat|" : "float|") + id);
                widgetMenu.DropDownItems.Add(item);
            }
        };
        tray.ContextMenuStrip = menu;
        tray.Visible = true;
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
                environment = await CoreWebView2Environment.CreateAsync(null, data);
                if (IsDisposed) return;
                await web.EnsureCoreWebView2Async(environment);
                web.CoreWebView2.NavigationStarting += (sender, args) =>
                {
                    Uri target;
                    args.Cancel = !Uri.TryCreate(args.Uri, UriKind.Absolute, out target)
                        || target.GetLeftPart(UriPartial.Authority) != Dashboard.GetLeftPart(UriPartial.Authority);
                };
                web.CoreWebView2.NewWindowRequested += (sender, args) => args.Handled = true;
                web.CoreWebView2.WebMessageReceived += (sender, args) => OnPageMessage(args);
                web.CoreWebView2.NavigationCompleted += (sender, args) =>
                {
                    if (args.IsSuccess)
                    {
                        loading.Visible = false;
                        web.Visible = Visible;
                        SendToDesk(Visible ? "active" : "idle");
                    }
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

    // The Widgets tab asks for floating widgets with "open|id|x|y|top", "close|id" and "closeall".
    private void OnPageMessage(CoreWebView2WebMessageReceivedEventArgs args)
    {
        Uri source;
        if (!Uri.TryCreate(args.Source, UriKind.Absolute, out source)
            || source.GetLeftPart(UriPartial.Authority) != Dashboard.GetLeftPart(UriPartial.Authority)) return;
        string text;
        try { text = args.TryGetWebMessageAsString(); }
        catch (ArgumentException) { return; }
        // Return to WebView2 before creating, hiding or disposing any other WebView.
        if (!exiting && IsHandleCreated)
            BeginInvoke(new Action(() => { if (!exiting && !IsDisposed) HandleDesk(text); }));
    }

    private void HandleDesk(string text)
    {
        string[] part = (text ?? "").Split('|');
        if (part[0] == "desk" && part.Length <= 81 && part.Length % 2 == 1)
        {
            desk.Clear();
            for (int i = 1; i < part.Length; i += 2)
                if (WidgetId.IsMatch(part[i]) && part[i+1].Length <= 28)
                    desk.Add(new KeyValuePair<string, string>(part[i], part[i+1]));
        }
        else if (part[0] == "open" && part.Length == 5 && WidgetId.IsMatch(part[1]))
            OpenWidget(part[1], part[2], part[3], part[4] == "1");
        else if (part[0] == "close" && part.Length == 2)
            HideWidget(part[1]);
        else if (part[0] == "closeall")
            foreach (string id in new List<string>(widgets.Keys)) HideWidget(id);
    }

    private void ReleaseParked()
    {
        recycle.Stop();
        var old = parked;
        parked = null;
        parkedId = null;
        if (old != null && !old.IsDisposed) old.Close();
    }

    private void HideWidget(string id)
    {
        WidgetWindow window;
        if (!widgets.TryGetValue(id, out window)) return;
        widgets.Remove(id);
        window.Park();
        ReleaseParked();
        parked = window;
        parkedId = id;
        recycle.Start();
    }

    private void OpenWidget(string id, string x, string y, bool top)
    {
        WidgetWindow window;
        if (widgets.TryGetValue(id, out window))
        {
            window.TopMost = top;
            window.Activate();
            return;
        }
        if (parkedId == id && parked != null && !parked.IsDisposed)
        {
            recycle.Stop();
            widgets[id] = window = parked;
            parkedId = null;
            parked = null;
            window.TopMost = top;
            window.ResumeWidget();
            return;
        }
        Point? at = null;
        int left, upper;
        if (int.TryParse(x, out left) && int.TryParse(y, out upper))
            foreach (var screen in Screen.AllScreens)
                if (screen.WorkingArea.Contains(left + 40, upper + 40)) { at = new Point(left, upper); break; }
        if (at == null)
        {
            var area = Screen.PrimaryScreen.WorkingArea;
            at = new Point(area.Right - 380 - widgets.Count * 30, area.Top + 40 + widgets.Count * 30);
        }
        window = new WidgetWindow(new Uri(Dashboard, "/widget.html#id=" + id), environment, at.Value, top);
        widgets[id] = window;
        window.Dismiss = () => {
            WidgetWindow current;
            if (!exiting && widgets.TryGetValue(id, out current) && current == window) HideWidget(id);
        };
        window.FormClosed += (sender, args) =>
        {
            WidgetWindow current;
            if (!widgets.TryGetValue(id, out current) || current != window) return;
            widgets.Remove(id);
            if (!exiting) SendToDesk("closed|" + id);
        };
        window.Show();
    }

    private void ShowError(string detail)
    {
        web.Visible = false;
        loading.Visible = true;
        status.Text = "SoundDeck could not open.\r\n" + detail;
        retry.Visible = true;
    }

    [STAThread]
    private static void Main(string[] args)
    {
        bool hidden = Array.IndexOf(args, "--tray") >= 0;
        bool first;
        using (var wake = new System.Threading.EventWaitHandle(false,
            System.Threading.EventResetMode.AutoReset, @"Local\SoundDeck.Desktop.Show", out first))
        {
            if (!first) { if (!hidden) wake.Set(); return; }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            using (var dashboard = new SoundDeckWindow(hidden))
            {
                var handle = dashboard.Handle;
                var listener = System.Threading.ThreadPool.RegisterWaitForSingleObject(wake, (state, timeout) =>
                {
                    try { dashboard.BeginInvoke(new Action(dashboard.RestoreDashboard)); }
                    catch (InvalidOperationException) { /* The desktop is shutting down. */ }
                }, null, System.Threading.Timeout.Infinite, false);
                try { Application.Run(dashboard); }
                finally { listener.Unregister(null); }
            }
        }
    }
}

// A floating widget: a borderless, optionally always-on-top window cut to the widget's outline.
// The page reports its outline as rounded rectangles ("shape|pixel ratio|width|height|x,y,w,h,8 radii;...") and
// sends screen-relative offsets while its body has pointer capture.
internal sealed class WidgetWindow : Form
{
    private Point? dragStart;
    public Action Dismiss;
    private string lastOutline;
    private bool sleeping;
    public void Park()
    {
        dragStart = null;
        sleeping = true;
        Post("idle");
        Hide();
    }

    public void ResumeWidget()
    {
        sleeping = false;
        Show();
        Post("active");
    }
    private readonly WebView2 web = new WebView2 { Dock = DockStyle.Fill };
    private readonly Uri page;
    private readonly CoreWebView2Environment environment;

    public WidgetWindow(Uri page, CoreWebView2Environment environment, Point at, bool top)
    {
        this.page = page;
        this.environment = environment;
        Text = "SoundDeck widget";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        FormBorderStyle = FormBorderStyle.None;
        ShowInTaskbar = false;
        MaximizeBox = false;
        MinimizeBox = false;
        StartPosition = FormStartPosition.Manual;
        Location = at;
        // Start roomy but invisible; the page's outline reveals and sizes the widget.
        ClientSize = new Size(900, 700);
        Region = new Region(new Rectangle(0, 0, 1, 1));
        TopMost = top;
        BackColor = Color.FromArgb(17, 20, 22);
        Controls.Add(web);
        Load += async (sender, args) => await Open();
        ResizeEnd += (sender, args) => Post("pos|" + Left + "|" + Top);
        Resize += (sender, args) => { if (WindowState != FormWindowState.Normal) WindowState = FormWindowState.Normal; };
    }

    protected override CreateParams CreateParams
    {
        get
        {
            var parameters = base.CreateParams;
            parameters.ExStyle |= 0x80;  // WS_EX_TOOLWINDOW keeps widgets out of Alt+Tab.
            return parameters;
        }
    }

    protected override void WndProc(ref Message message)
    {
        if (message.Msg == 0xA3) return;  // A double-click on the drag area must not maximise the widget.
        if (message.Msg == 0x112 && ((int)message.WParam & 0xFFF0) == 0xF030) return;
        base.WndProc(ref message);
    }

    private async Task Open()
    {
        try
        {
            await web.EnsureCoreWebView2Async(environment);
            if (IsDisposed || Disposing) return;
            var core = web.CoreWebView2;
            // WebView2 non-client hit regions can stall the UI thread for multiple shaped windows.
            core.Settings.IsNonClientRegionSupportEnabled = false;
            core.Settings.AreDefaultContextMenusEnabled = false;
            core.Settings.IsStatusBarEnabled = false;
            core.Settings.IsZoomControlEnabled = false;
            web.DefaultBackgroundColor = Color.Transparent;
            core.NavigationStarting += (sender, args) =>
            {
                Uri target;
                args.Cancel = !Uri.TryCreate(args.Uri, UriKind.Absolute, out target)
                    || target.GetLeftPart(UriPartial.Authority) != page.GetLeftPart(UriPartial.Authority);
            };
            core.NewWindowRequested += (sender, args) => args.Handled = true;
            core.WebMessageReceived += (sender, args) => OnMessage(args);
            core.NavigationCompleted += (sender, args) => {
                if (sleeping && !IsDisposed) Post("idle");
            };
            core.Navigate(page.AbsoluteUri);
        }
        catch (Exception) { if (!IsDisposed) Close(); }
    }

    private void Post(string message)
    {
        if (web.CoreWebView2 != null) web.CoreWebView2.PostWebMessageAsString(message);
    }

    private void OnMessage(CoreWebView2WebMessageReceivedEventArgs args)
    {
        string text;
        try { text = args.TryGetWebMessageAsString(); }
        catch (ArgumentException) { return; }
        if (IsDisposed || !IsHandleCreated || sleeping) return;
        BeginInvoke(new Action(() => {
            if (!IsDisposed && !Disposing && !sleeping) HandleWidget(text);
        }));
    }

    private void HandleWidget(string text)
    {
        if (text == lastOutline) return;
        string[] part = (text ?? "").Split('|');
        if (part[0] == "drag") dragStart = Location;
        else if ((part[0] == "move" || part[0] == "drop") && part.Length == 3 && dragStart.HasValue)
        {
            int dx, dy;
            if (int.TryParse(part[1], out dx) && int.TryParse(part[2], out dy)
                && Math.Abs((long)dx) < 65536 && Math.Abs((long)dy) < 65536)
            {
                var target = new Point(dragStart.Value.X + dx, dragStart.Value.Y + dy);
                if (Location != target) Location = target;
            }
            if (part[0] == "drop")
            {
                dragStart = null;
                Post("pos|" + Left + "|" + Top);
            }
        }
        else if (part[0] == "close") { if (Dismiss != null) Dismiss(); else Close(); }
        else if (part[0] == "top") TopMost = part.Length > 1 && part[1] == "1";
        else if (part[0] == "shape" && part.Length == 5) { lastOutline = text; Shape(part); }
    }

    private static bool Number(string text, out float value)
    {
        return float.TryParse(text, NumberStyles.Float, CultureInfo.InvariantCulture, out value) && !float.IsNaN(value) && !float.IsInfinity(value);
    }

    private void Shape(string[] part)
    {
        // The page measures in CSS pixels; its pixel ratio converts them to this window's pixels.
        float scale, width, height;
        if (!Number(part[1], out scale) || !Number(part[2], out width) || !Number(part[3], out height)) return;
        scale = Math.Min(Math.Max(scale, .5f), 4f);
        width = Math.Min(Math.Max(width, 24), 2000) * scale;
        height = Math.Min(Math.Max(height, 24), 2000) * scale;
        using (var outline = new GraphicsPath(FillMode.Winding))
        {
            foreach (string piece in part[4].Split(';'))
            {
                string[] field = piece.Split(',');
                if (field.Length != 12) continue;
                var value = new float[12];
                bool valid = true;
                for (int i = 0; i < 12 && valid; i++) { valid = Number(field[i], out value[i]); value[i] *= scale; }
                if (valid) AddRounded(outline, value);
            }
            var desired = new Size((int)Math.Ceiling(width), (int)Math.Ceiling(height));
            if (ClientSize != desired) ClientSize = desired;
            var previous = Region;
            Region = outline.PointCount > 0 ? new Region(outline) : null;
            if (previous != null) previous.Dispose();
        }
    }

    // x, y, width, height, then the horizontal and vertical radius of each corner clockwise from top left.
    private static void AddRounded(GraphicsPath path, float[] v)
    {
        float x = v[0], y = v[1], w = v[2], h = v[3];
        if (w < 1 || h < 1) return;
        path.StartFigure();
        Corner(path, x, y, v[4], v[5], 180);
        Corner(path, x + w - 2 * v[6], y, v[6], v[7], 270);
        Corner(path, x + w - 2 * v[8], y + h - 2 * v[9], v[8], v[9], 0);
        Corner(path, x, y + h - 2 * v[11], v[10], v[11], 90);
        path.CloseFigure();
    }

    private static void Corner(GraphicsPath path, float left, float top, float rx, float ry, float start)
    {
        if (rx >= .5f && ry >= .5f) { path.AddArc(left, top, 2 * rx, 2 * ry, start, 90); return; }
        float px = start == 0 || start == 270 ? left + 2 * rx : left, py = start == 0 || start == 90 ? top + 2 * ry : top;
        path.AddLine(px, py, px, py);
    }
}

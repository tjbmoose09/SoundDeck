using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Automation;

// Browser chrome and provider playback controls are accessed through Windows UI Automation.
// Enter is addressed to the selected browser window. The clipboard and global keyboard are unused.
internal static class MusicWindow
{
    private delegate bool VisitWindow(IntPtr handle, IntPtr argument);
    [DllImport("user32.dll")] private static extern bool EnumWindows(VisitWindow visit, IntPtr argument);
    [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr handle);
    [DllImport("user32.dll")] private static extern bool IsIconic(IntPtr handle);
    [DllImport("user32.dll")] private static extern bool ShowWindowAsync(IntPtr handle, int command);
    [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr handle, out uint process);
    [DllImport("user32.dll")] private static extern bool PostMessage(IntPtr handle, uint message, IntPtr w, IntPtr l);
    private sealed class Browser
    {
        public IntPtr Handle;
        public AutomationElement Root;
        public string Name;
    }
    private static readonly Dictionary<string,string> Browsers = new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase) {
        {"firefox","Firefox"}, {"msedge","Edge"}, {"chrome","Chrome"}, {"brave","Brave"},
        {"vivaldi","Vivaldi"}, {"opera","Opera"}, {"librewolf","LibreWolf"}, {"floorp","Floorp"}
    };
    private static readonly TreeScope Desc = TreeScope.Descendants;
    private static long onlyWindow;

    private static List<Browser> Windows()
    {
        var result = new List<Browser>();
        EnumWindows(delegate(IntPtr h, IntPtr unused) {
            if (!IsWindowVisible(h) || (onlyWindow != 0 && h.ToInt64() != onlyWindow)) return true;
            uint pid;
            GetWindowThreadProcessId(h, out pid);
            try {
                string name;
                using (var p = Process.GetProcessById((int)pid)) {
                    if (!Browsers.TryGetValue(p.ProcessName, out name)) return true;
                }
                var root = AutomationElement.FromHandle(h);
                if (root.Current.ControlType == ControlType.Window || root.Current.ClassName == "MozillaWindowClass")
                    result.Add(new Browser {Handle=h, Root=root, Name=name});
            } catch (Exception) { /* A window may close during enumeration. */ }
            return true;
        }, IntPtr.Zero);
        return result;
    }
    private static Condition TypeIs(ControlType type) { return new PropertyCondition(AutomationElement.ControlTypeProperty, type); }
    private static Condition IdIs(string id) { return new PropertyCondition(AutomationElement.AutomationIdProperty, id); }
    private static Condition Named(string name) { return new PropertyCondition(AutomationElement.NameProperty, name); }
    private static T Pattern<T>(AutomationElement e, AutomationPattern pattern) where T:class
    {
        object value;
        return e != null && e.TryGetCurrentPattern(pattern,out value) ? (T)value : null;
    }
    private static bool ChromeElement(AutomationElement el)
    {
        for (var parent=TreeWalker.ControlViewWalker.GetParent(el); parent!=null; parent=TreeWalker.ControlViewWalker.GetParent(parent)) {
            if (parent.Current.ControlType == ControlType.Document) return false;
            if (parent.Current.ControlType == ControlType.Window) break;
        }
        return true;
    }
    private static string Brand(string name)
    {
        if (Regex.IsMatch(name, @"(?:^| [-–—] )YouTube(?:\s+[-–—].*)?$", RegexOptions.IgnoreCase)) return "video";
        if (Regex.IsMatch(name, @"\bYouTube Music\b", RegexOptions.IgnoreCase)) return "youtube";
        if (Regex.IsMatch(name, @"\bSoundCloud\b", RegexOptions.IgnoreCase)) return "soundcloud";
        return "";
    }
    private static Uri ReadUri(AutomationElement e)
    {
        var v=Pattern<ValuePattern>(e,ValuePattern.Pattern);
        Uri uri;
        if (v == null) return null;
        string value=v.Current.Value.Trim();
        if (!value.Contains("://")) value="https://"+value;
        return Uri.TryCreate(value,UriKind.Absolute,out uri) && uri.Scheme=="https" && uri.IsDefaultPort && uri.UserInfo=="" ? uri : null;
    }
    private static bool Host(Uri uri, string service)
    {
        if (uri==null) return false;
        if (service=="video") return uri.Host=="www.youtube.com" || uri.Host=="youtube.com" || uri.Host=="m.youtube.com";
        return uri.Host==(service=="youtube" ? "music.youtube.com" : "soundcloud.com");
    }
    private static bool Same(Uri uri, Uri song)
    {
        if (uri==null || uri.Host!=song.Host || uri.AbsolutePath.TrimEnd('/')!=song.AbsolutePath.TrimEnd('/')) return false;
        return song.Host=="soundcloud.com" || song.Query.TrimStart('?').Split('&').Where(q=>q.StartsWith("v="))
            .Any(q=>uri.Query.TrimStart('?').Split('&').Contains(q));
    }
    private static AutomationElement Address(Browser b)
    {
        var firefox=b.Root.FindFirst(Desc,IdIs("urlbar-input"));
        if (firefox!=null && ChromeElement(firefox)) return firefox;
        foreach (AutomationElement e in b.Root.FindAll(Desc,TypeIs(ControlType.Edit))) {
            string name=e.Current.Name;
            if ((name.IndexOf("address",StringComparison.OrdinalIgnoreCase)>=0 || e.Current.AccessKey=="Ctrl+L") && ChromeElement(e))
                return e;
        }
        return null;
    }
    private static bool AddressEntered(AutomationElement address, Uri song)
    {
        var value=ReadUri(address);
        return song.Query.Contains("&t=") ? value==song : Same(value,song);
    }
    private static AutomationElement TrackDocument(Browser b,Uri song)
    {
        foreach(AutomationElement page in b.Root.FindAll(Desc,TypeIs(ControlType.Document))) {
            if(Same(ReadUri(page),song) && ChromeElement(page)) return page;
        }
        return null;
    }
    private static bool IsSelected(AutomationElement tab)
    {
        var p=Pattern<SelectionItemPattern>(tab,SelectionItemPattern.Pattern);
        return p!=null && p.Current.IsSelected;
    }
    private static void Select(AutomationElement tab)
    {
        var p=Pattern<SelectionItemPattern>(tab,SelectionItemPattern.Pattern);
        if(p!=null && !p.Current.IsSelected) p.Select();
    }
    private static void Enter(Browser b)
    {
        PostMessage(b.Handle,0x100,(IntPtr)13,(IntPtr)0x001c0001);
        PostMessage(b.Handle,0x101,(IntPtr)13,new IntPtr(unchecked((int)0xc01c0001)));
    }
    private static bool Navigate(Browser b,string service,Uri song)
    {
        var address=Address(b);
        var current=ReadUri(address);
        if (!Host(current,service)) return false;
        if (!song.Query.Contains("&t=") && Same(current,song) && TrackDocument(b,song)!=null) return true;
        var v=Pattern<ValuePattern>(address,ValuePattern.Pattern);
        if(v==null || v.Current.IsReadOnly) return false;
        if(IsIconic(b.Handle)) ShowWindowAsync(b.Handle,9);
        for(int attempt=0;attempt<2;attempt++) {
            if(!Host(ReadUri(address),service)) return false;
            address.SetFocus();
            if(address.Current.AutomationId=="urlbar-input") {
                // Firefox exposes the committed URL through ValuePattern while its editor is opening.
                // Select and type in the actual address editor, then check the full URL before Enter.
                var text=Pattern<TextPattern>(address,TextPattern.Pattern);
                for(int i=0;i<8 && !address.Current.HasKeyboardFocus;i++) Thread.Sleep(50);
                if(text==null || !address.Current.HasKeyboardFocus) continue;
                text.DocumentRange.Select();
                foreach(char c in song.AbsoluteUri) PostMessage(b.Handle,0x102,(IntPtr)c,(IntPtr)1);
            } else v.SetValue(song.AbsoluteUri);
            for(int i=0;i<12 && !AddressEntered(address,song);i++) Thread.Sleep(40);
            if (!AddressEntered(address,song)) continue;
            Enter(b);
            for(int i=0;i<22;i++) {
                Thread.Sleep(100);
                if(TrackDocument(b,song)!=null && Same(ReadUri(address),song)) return true;
            }
        }
        return false;
    }
    private static string Reuse(string service, Uri song)
    {
        foreach(var b in Windows()) try {
            var tabs=b.Root.FindAll(Desc,TypeIs(ControlType.TabItem)).Cast<AutomationElement>().Where(ChromeElement).ToList();
            var previous=tabs.FirstOrDefault(IsSelected);
            var address=Address(b);
            if((address==null && TrackDocument(b,song)!=null) || (Host(ReadUri(address),service) && Navigate(b,service,song)))
                return "reused|"+b.Name+"|"+b.Handle.ToInt64();
            foreach(var tab in tabs.Where(t=>Brand(t.Current.Name)==service && !IsSelected(t))) {
                Select(tab);
                Thread.Sleep(150);
                if(IsSelected(tab) && Navigate(b,service,song)) return "reused|"+b.Name+"|"+b.Handle.ToInt64();
                if(previous!=null && IsSelected(tab)) Select(previous);
            }
        } catch (Exception) { }
        return "";
    }
    private static IEnumerable<string> Detect()
    {
        var services=new List<string>();
        foreach(var b in Windows()) try {
            var url=ReadUri(Address(b));
            if(url==null) url=ReadUri(b.Root.FindFirst(Desc,TypeIs(ControlType.Document)));
            foreach(string s in new[]{"youtube","soundcloud","video"}) if(Host(url,s) && !services.Contains(s)) services.Add(s);
            foreach(AutomationElement tab in b.Root.FindAll(Desc,TypeIs(ControlType.TabItem))) {
                string service=Brand(tab.Current.Name);
                if(service!="" && ChromeElement(tab) && !services.Contains(service)) services.Add(service);
            }
        } catch(Exception) { }
        return services;
    }
    private static string Playback(string service,Uri song)
    {
        int requests=0;
        long nextRequest=600;
        string adBrowser=null;
        var timer=Stopwatch.StartNew();
        while(timer.ElapsedMilliseconds<14000) {
            foreach(var b in Windows()) try {
                var address=Address(b);
                if(address!=null && !Same(ReadUri(address),song)) continue;
                var doc=TrackDocument(b,song);
                if(doc==null) continue;
                if(service=="soundcloud") {
                    foreach(AutomationElement frame in doc.FindAll(Desc,TypeIs(ControlType.Document))) {
                        var src=ReadUri(frame);
                        if(src!=null && src.Host=="secure.soundcloud.com" && src.AbsolutePath=="/web-auth"
                            && !frame.Current.IsOffscreen && (src.Fragment+src.Query).Contains("is_visible=true"))
                            return "signin|"+b.Name;
                    }
                }
                var region=doc;
                if(service=="video") {
                    region=doc.FindFirst(Desc,new OrCondition(IdIs("movie_player"),Named("YouTube Video Player"),Named("YouTube video player"))) ?? doc;
                } else if(service=="youtube") {
                    region=doc.FindFirst(Desc,new OrCondition(Named("Player bar"),IdIs("player-bar")));
                    if(region==null) continue;
                    var ad=region.FindFirst(Desc,new OrCondition(Named("Video will play after ad"),Named("Sponsored")));
                    adBrowser=ad!=null && !ad.Current.IsOffscreen ? b.Name : null;
                }
                var buttons=new OrCondition(TypeIs(ControlType.Button),TypeIs(ControlType.Hyperlink));
                Condition pauseNames=service=="video" ? new OrCondition(Named("Pause (k)"),Named("Pause keyboard shortcut k")) :
                    new OrCondition(Named("Pause"),Named("Pause button"));
                var pause=region.FindFirst(Desc,new AndCondition(buttons,pauseNames));
                if(pause!=null && !pause.Current.IsOffscreen) return (adBrowser==null ? "playing|" : "ad|")+b.Name;
                if(requests>=2 || timer.ElapsedMilliseconds<nextRequest) continue;
                Condition playNames=service=="video" ? new OrCondition(Named("Play (k)"),Named("Play keyboard shortcut k")) :
                    new OrCondition(Named("Play"),Named("Play button"));
                var play=region.FindFirst(Desc,new AndCondition(buttons,playNames));
                var invoke=Pattern<InvokePattern>(play,InvokePattern.Pattern);
                if(invoke!=null && play.Current.IsEnabled && !play.Current.IsOffscreen) {
                    if(requests==0) invoke.Invoke();
                    else {
                        play.SetFocus();
                        if(play.Current.HasKeyboardFocus) Enter(b);
                    }
                    requests++;
                    nextRequest=timer.ElapsedMilliseconds+3000;
                }
            } catch(Exception) { }
            Thread.Sleep(320);
        }
        if(adBrowser!=null) return "ad|"+adBrowser;
        return requests>0 ? "requested" : "opened";
    }
    [MTAThread]
    public static int Main(string[] args)
    {
        try {
            long.TryParse(Environment.GetEnvironmentVariable("SOUNDDECK_TEST_WINDOW"),out onlyWindow);
            if(args.Length==1 && args[0]=="list") { foreach(string s in Detect()) Console.WriteLine(s); return 0; }
            if(args.Length==4 && args[0]=="play") {
                long handle;
                if(!long.TryParse(args[3],out handle) || handle<=0 || (onlyWindow!=0 && onlyWindow!=handle)) return 2;
                onlyWindow=handle;
            } else if(args.Length!=3) return 2;
            if(args[1]!="youtube" && args[1]!="soundcloud" && args[1]!="video") return 2;
            Uri song=new Uri(args[2]);
            if(song.Scheme!="https" || !song.IsDefaultPort || song.UserInfo!="" || !Host(song,args[1])) return 2;
            if(args[1]=="video" && !Regex.IsMatch(song.AbsoluteUri,@"\Ahttps://www\.youtube\.com/watch\?v=[A-Za-z0-9_-]{11}(&t=[0-9]+s)?\z")) return 2;
            if(args[0]=="reuse") Console.WriteLine(Reuse(args[1],song));
            else if(args[0]=="play") Console.WriteLine(Playback(args[1],song));
            else return 2;
            return 0;
        } catch(Exception) { return 1; }
    }
}

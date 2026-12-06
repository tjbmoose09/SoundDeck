// JXA runs inside osascript. Only known music hosts can be selected.
function run(args) {
  const [mode, service, url] = args;
  const found = new Set();
  for (const name of ["Safari", "Google Chrome", "Microsoft Edge", "Brave Browser"]) {
    try {
      const app = Application(name);
      if (!app.running()) continue;
      for (const win of app.windows()) {
        const tabs = win.tabs();
        for (let index=0; index<tabs.length; index++) {
          const tab = tabs[index], location = String(tab.url());
          const provider = /^https:\/\/music\.youtube\.com(?:\/|$)/i.test(location) ? "youtube" :
            /^https:\/\/soundcloud\.com(?:\/|$)/i.test(location) ? "soundcloud" : "";
          if (!provider) continue;
          found.add(provider);
          if (mode==="reuse" && provider===service) {
            tab.url = url;
            if (name==="Safari") win.currentTab = tab;
            else win.activeTabIndex = index+1;
            app.activate();
            return name;
          }
        }
      }
    } catch (_) { /* The user may limit Automation access to individual browsers. */ }
  }
  return mode==="list" ? Array.from(found).join("\n") : "";
}

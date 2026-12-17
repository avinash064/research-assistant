import Cocoa
import WebKit

#if CHECK
let port = Int(CommandLine.arguments[1])!
#else
let port = 8770
#endif
let origin = URL(string: "http://127.0.0.1:\(port)")!
let routes = [("All Papers", "/#/catalog"), ("Search", "/#/search"), ("Paper Blog", "/#/blog"),
              ("Figures", "/studio/#/figures"), ("Architectures", "/studio/#/arch"),
              ("Workspace", "/workspace"), ("Studio", "/studio/")]

final class Studio: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKDownloadDelegate {
    let window = NSWindow(contentRect: NSMakeRect(0,0,1320,870), styleMask: [.titled,.closable,.miniaturizable,.resizable],
                          backing: .buffered, defer: false)
    let browser: WKWebView
    var server: Process?
    var ready = false
    let nav = NSSegmentedControl(labels: routes.map { $0.0 }, trackingMode: .momentary, target: nil, action: nil)

    override init() {
        let config = WKWebViewConfiguration()
        #if CHECK
        config.websiteDataStore = .nonPersistent()
        #endif
        config.preferences.isElementFullscreenEnabled = true
        browser = WKWebView(frame: .zero, configuration: config)
        super.init()
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        window.title = "Research Intelligence Studio"
        window.minSize = NSSize(width: 910, height: 620)
        window.setContentSize(NSSize(width: min(1320, (NSScreen.main?.visibleFrame.width ?? 1300)-44),
                                     height: min(870, (NSScreen.main?.visibleFrame.height ?? 840)-80)))
        window.center()
        window.setFrameAutosaveName("RISMain")
        window.isReleasedWhenClosed = false
        let root = window.contentView!
        browser.navigationDelegate = self
        browser.allowsBackForwardNavigationGestures = true
        let back = NSButton(title: "‹", target: self, action: #selector(goBack))
        let forward = NSButton(title: "›", target: self, action: #selector(goForward))
        let reload = NSButton(title: "↻", target: self, action: #selector(refresh))
        back.toolTip = "Back"; forward.toolTip = "Forward"; reload.toolTip = "Reload"
        nav.target = self; nav.action = #selector(selectPage); nav.isEnabled = false
        let bar = NSStackView(views: [back, forward, reload, nav])
        bar.spacing = 6
        for v in [bar, browser] as [NSView] {
            v.translatesAutoresizingMaskIntoConstraints = false
            root.addSubview(v)
        }
        NSLayoutConstraint.activate([
            bar.topAnchor.constraint(equalTo: root.topAnchor, constant: 9),
            bar.leadingAnchor.constraint(equalTo: root.leadingAnchor, constant: 14),
            browser.topAnchor.constraint(equalTo: bar.bottomAnchor, constant: 9),
            browser.leadingAnchor.constraint(equalTo: root.leadingAnchor),
            browser.trailingAnchor.constraint(equalTo: root.trailingAnchor),
            browser.bottomAnchor.constraint(equalTo: root.bottomAnchor)])
        let menu = NSMenu()
        func submenu(_ title: String) -> NSMenu {
            let m = NSMenu(title: title)
            menu.addItem(withTitle: title, action: nil, keyEquivalent: "").submenu = m
            return m
        }
        let app = submenu("RIS Studio")
        app.addItem(withTitle: "Hide RIS Studio", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        app.addItem(withTitle: "Quit RIS Studio", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let edit = submenu("Edit")
        for (name, command, key) in [("Undo","undo:","z"),("Cut","cut:","x"),("Copy","copy:","c"),
                                      ("Paste","paste:","v"),("Select All","selectAll:","a")] {
            edit.addItem(withTitle: name, action: Selector(command), keyEquivalent: key)
        }
        let view = submenu("View")
        for (label, action, key) in [("Back",#selector(goBack),"["),("Forward",#selector(goForward),"]"),
                                     ("Reload",#selector(refresh),"r")] {
            view.addItem(withTitle: label, action: action, keyEquivalent: key).target = self
        }
        for (i,route) in routes.enumerated() {
            let item = view.addItem(withTitle: route.0, action: #selector(menuPage(_:)), keyEquivalent: String(i+1))
            item.target = self; item.tag = i
        }
        NSApp.mainMenu = menu
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        browser.loadHTMLString("<body style='font:18px system-ui;padding:60px'>Opening your research library…</body>", baseURL: nil)
        connect(0)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
    @objc func goBack() { browser.goBack() }
    @objc func goForward() { browser.goForward() }
    @objc func refresh() { if ready { browser.reload() } else { connect(0) } }
    @objc func selectPage() { open(nav.selectedSegment) }
    @objc func menuPage(_ item: NSMenuItem) { open(item.tag) }
    func open(_ i: Int) {
        guard ready, routes.indices.contains(i) else { return }
        browser.load(URLRequest(url: URL(string: routes[i].1, relativeTo: origin)!.absoluteURL))
    }
    func failed(_ text: String) {
        ready = false; nav.isEnabled = false
        let alert = NSAlert()
        alert.messageText = "RIS could not open the library"
        alert.informativeText = text
        alert.addButton(withTitle: "Retry"); alert.addButton(withTitle: "Close")
        alert.beginSheetModal(for: window) { answer in
            if answer == .alertFirstButtonReturn { self.connect(0) } else { NSApp.terminate(nil) }
        }
    }
    // When RIS runs as a login service (deploy/ris-service.sh install), the app never starts a second backend: right
    // after a restart the service may still be starting, and a backend started here would hold port 8770 and lock the
    // service (and the tailnet addresses) out. The app asks launchd to start the service and waits for it instead.
    var managedByService: Bool {
        FileManager.default.fileExists(atPath: NSHomeDirectory() + "/Library/LaunchAgents/com.ris.server.plist")
    }
    func startService() {
        let task = Process()
        task.executableURL = URL(fileURLWithPath: "/bin/launchctl")
        task.arguments = ["kickstart", "gui/\(getuid())/com.ris.server"]
        task.standardOutput = FileHandle.nullDevice
        task.standardError = FileHandle.nullDevice
        try? task.run()
    }
    func startServer() throws {
        if managedByService { startService(); return }
        let resources = Bundle.main.resourceURL!
        let project = try String(contentsOf: resources.appendingPathComponent("ProjectPath"), encoding: .utf8)
        let root = URL(fileURLWithPath: project, isDirectory: true)
        let bin = root.deletingLastPathComponent().appendingPathComponent(".venv-grounding/bin")
        let task = Process()
        task.executableURL = bin.appendingPathComponent("python")
        task.arguments = ["-B", "-m", "ris.cli", "up"]
        task.currentDirectoryURL = root
        var env = ProcessInfo.processInfo.environment
        env["RIS_REPO_ROOT"] = project
        env["RIS_DATA_DIR"] = root.appendingPathComponent("var").path
        env["PYTHONPATH"] = resources.appendingPathComponent("backend").path
        env["PATH"] = bin.path + ":/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
        task.environment = env
        task.standardInput = FileHandle.nullDevice
        try task.run()
        server = task
    }
    func connect(_ attempt: Int) {
        var request = URLRequest(url: origin, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 2)
        request.httpShouldHandleCookies = false
        URLSession.shared.dataTask(with: request) { data, response, error in
            DispatchQueue.main.async {
                if let data = data, let page = String(data: data, encoding: .utf8),
                   response?.url?.host == "127.0.0.1", page.contains("<title>RIS Online</title>"), page.contains("#/catalog") {
                    self.ready = true; self.nav.isEnabled = true; self.open(0)
                    #if CHECK
                    self.check()
                    #endif
                    return
                }
                if response != nil { self.failed("Port 8770 is serving a different application or an older RIS version."); return }
                if attempt == 0 && self.server?.isRunning != true {
                    do { try self.startServer() } catch { self.failed(error.localizedDescription); return }
                }
                if attempt >= (self.managedByService ? 300 : 60) {
                    self.failed(self.managedByService
                        ? "The RIS service did not start. In Terminal: deploy/ris-service.sh status, then logs server."
                        : "Check the project folder, Python environment and local PostgreSQL service."); return }
                DispatchQueue.main.asyncAfter(deadline: .now()+0.4) { self.connect(attempt+1) }
            }
        }.resume()
    }
    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        if (error as NSError).code == NSURLErrorCannotConnectToHost { ready = false; connect(0) }
    }
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = action.request.url else { decisionHandler(.cancel); return }
        if url.scheme == "about" || url.scheme == "blob" { decisionHandler(.allow); return }
        if url.scheme == "http", url.host == origin.host, url.port == port {
            if action.shouldPerformDownload { decisionHandler(.download); return }
            if action.targetFrame == nil { webView.load(action.request); decisionHandler(.cancel); return }
            decisionHandler(.allow); return
        }
        if action.navigationType == .linkActivated && ["https","http"].contains(url.scheme ?? "") {
            NSWorkspace.shared.open(url)
        }
        decisionHandler(.cancel)
    }
    func webView(_ webView: WKWebView, decidePolicyFor response: WKNavigationResponse,
                 decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        let disposition = (response.response as? HTTPURLResponse)?.value(forHTTPHeaderField: "Content-Disposition") ?? ""
        decisionHandler(!response.canShowMIMEType || disposition.hasPrefix("attachment") ? .download : .allow)
    }
    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) {
        download.delegate = self
    }
    func webView(_ webView: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) {
        download.delegate = self
    }
    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse, suggestedFilename: String,
                  completionHandler: @escaping (URL?) -> Void) {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = (suggestedFilename as NSString).lastPathComponent
        panel.beginSheetModal(for: window) { result in completionHandler(result == .OK ? panel.url : nil) }
    }
}

let application = NSApplication.shared
application.setActivationPolicy(.regular)
let studio = Studio()
application.delegate = studio
application.run()

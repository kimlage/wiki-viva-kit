import AppKit
import WebKit

let checking = CommandLine.arguments.contains("--check")
let bundle = Bundle.main
let info = bundle.infoDictionary!
let name = info["CFBundleName"] as! String
let appVersion = info["CFBundleShortVersionString"] as! String
let port = info["DeskPort"] as! Int
let origin = "http://127.0.0.1:\(port)"
let resources = bundle.resourceURL!
let dark = NSColor(srgbRed: 0.07, green: 0.08, blue: 0.10, alpha: 1)

func own(_ source: WKSecurityOrigin) -> Bool {
    source.protocol == "http" && source.host == "127.0.0.1" && source.port == port
}

func local(_ url: URL) -> Bool {
    url.scheme == "http" && url.host == "127.0.0.1" && url.port == port &&
        url.user == nil && url.password == nil && ["/", "/index.html"].contains(url.path)
}

func command(_ action: String) -> Process {
    let process = Process()
    process.executableURL = URL(fileURLWithPath: info["DeskPython"] as! String)
    process.currentDirectoryURL = URL(fileURLWithPath: "/")
    process.arguments = ["-IB", resources.appendingPathComponent("connect.py").path, action]
    process.standardInput = FileHandle.nullDevice
    process.standardOutput = FileHandle.nullDevice
    process.standardError = FileHandle.nullDevice
    return process
}

// The code travels only from the helper's stdout to the local WebView.
func helper(_ action: String, then: @escaping (String) -> Void) {
    let process = command(action), output = Pipe()
    process.standardOutput = output
    DispatchQueue.global().async {
        var result = ""
        do {
            try process.run()
            process.waitUntilExit()
            if process.terminationStatus == 0 {
                result = String(data: output.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8)?
                    .trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
            }
        } catch {}
        let answer = result
        DispatchQueue.main.async { then(answer) }
    }
}

class Desk: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKScriptMessageHandler {
    let started = ProcessInfo.processInfo.systemUptime
    var web: WKWebView!
    var window: NSWindow!
    var renewed = false
    var busy = false
    var pageVersion: String?
    var contract: Int?
    var errors = [String]()
    var badge: Int?
    var retry: Timer?
    var recovering = false
    var service: Process?
    var usingExternalDesk = false

    func applicationDidFinishLaunching(_ notification: Notification) {
        let config = WKWebViewConfiguration()
        config.applicationNameForUserAgent = "WikiVivaDesk/" + appVersion
        config.userContentController.add(self, name: "desk")
        config.userContentController.addScriptMessageHandler(self, contentWorld: .page, name: "deskSignIn")
        web = WKWebView(frame: NSRect(x: 0, y: 0, width: 1200, height: 800), configuration: config)
        web.underPageBackgroundColor = dark
        web.navigationDelegate = self
        window = NSWindow(contentRect: web.frame, styleMask: [.titled, .resizable, .closable, .miniaturizable],
                          backing: .buffered, defer: false)
        window.title = name
        window.backgroundColor = dark
        window.appearance = NSAppearance(named: .darkAqua)
        window.isReleasedWhenClosed = false
        window.center()
        window.setFrameAutosaveName("Desk")
        menus()
        NSWorkspace.shared.notificationCenter.addObserver(self, selector: #selector(wake),
            name: NSWorkspace.didWakeNotification, object: nil)
        if checking {
            DispatchQueue.main.asyncAfter(deadline: .now() + 55) {
                self.errors.append("timeout")
                self.report(nil)
            }
        } else { show() }
        connect()
    }

    func show() {
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if !checking { show(); wake() }
        return true
    }

    func ensureDesk(_ ready: @escaping (String) -> Void) {
        guard FileManager.default.isExecutableFile(atPath: info["DeskPython"] as! String) else { return ready("reinstall") }
        // A desk already serving this window may briefly release its port during an upgrade.
        helper(usingExternalDesk ? "wait" : "probe") { status in
            if status == "ready" || status == "readonly" {
                self.usingExternalDesk = self.service?.isRunning != true
            }
            guard status == "down" else { return ready(status) }
            self.usingExternalDesk = false
            if self.service?.isRunning != true {
                // Only this window's own desk needs the kit. Another desk may outlive the version that installed the app.
                guard FileManager.default.fileExists(atPath: (info["DeskKit"] as! String) + "/wiki_core/web/desk.py")
                else { return ready("reinstall") }
                let child = command("serve")
                child.standardInput = Pipe()
                do { try child.run() } catch { return ready("down") }
                self.service = child
            }
            helper("wait", then: ready)
        }
    }

    func stopDesk() {
        cancelRetry()
        guard let child = service, child.isRunning else { return }
        (child.standardInput as? Pipe)?.fileHandleForWriting.closeFile()
        child.waitUntilExit()
    }

    func applicationWillTerminate(_ notification: Notification) { stopDesk() }

    func cancelRetry() {
        recovering = false
        retry?.invalidate()
        retry = nil
    }

    // Keep the page and its drafts. Only a successful page read ends recovery.
    func retryPage() {
        guard !recovering else { return }
        recovering = true
        ensureDesk { status in
            guard self.recovering else { return }
            self.retry = Timer.scheduledTimer(withTimeInterval: 5, repeats: false) { _ in
                self.recovering = false
                self.retryPage()
            }
            if ["ready", "readonly"].contains(status) { self.wake() }
        }
    }

    @objc func connect() {
        guard !busy else { return }
        cancelRetry()
        busy = true
        renewed = false
        ensureDesk { status in
            if status == "reinstall" { return self.failed(status) }
            if status == "unknown" { return self.failed("port_in_use") }
            guard ["ready", "readonly"].contains(status) else { return self.failed("service") }
            self.web.load(URLRequest(url: URL(string: origin + "/index.html?load=" + UUID().uuidString)!))
        }
    }

    // A loaded document always wins, even when an older or newer page has no compatible adapter.
    func webView(_ view: WKWebView, didCommit navigation: WKNavigation!) {
        cancelRetry()
        contract = nil
        pageVersion = nil
        updateBadge(nil)
        window.contentView = web
        window.makeFirstResponder(web)
    }

    func webView(_ view: WKWebView, didFinish navigation: WKNavigation!) {
        view.evaluateJavaScript("[window.wikiVivaDesk?.version ?? null, window.wikiVivaDesk?.kit ?? null]") { result, _ in
            let fields = result as? [Any]
            self.contract = fields?.first as? Int
            self.pageVersion = fields?.last as? String
            if self.contract != 1 {
                self.busy = false
                self.updateBadge(nil)
                if checking { self.report(nil) }
            }
        }
    }

    func updateBadge(_ count: Int?) {
        badge = count
        if !checking { NSApp.dockTile.badgeLabel = count.flatMap { $0 > 0 ? String($0) : nil } }
    }

    // Only connection and navigation failures have a native retry panel.
    func failed(_ message: String) {
        busy = false
        cancelRetry()
        outage(message)
        if checking {
            errors.append(message)
            report(nil)
        } else {
            retry = Timer.scheduledTimer(withTimeInterval: 5, repeats: false) { _ in self.connect() }
        }
    }

    func report(_ canAnswer: Bool?, title: String? = nil) {
        let result: [String: Any] = [
            "title": title ?? web.title ?? "", "can_answer": canAnswer as Any, "errors": errors,
            "elapsed_ms": Int((ProcessInfo.processInfo.systemUptime - started) * 1000),
            "badge": badge as Any, "renewed": renewed, "page_shown": window.contentView === web,
            "app_version": appVersion, "page_version": pageVersion as Any, "contract_version": contract as Any
        ]
        stopDesk()
        print(String(data: try! JSONSerialization.data(withJSONObject: result), encoding: .utf8)!)
        exit(errors.isEmpty ? 0 : 1)
    }

    func trusted(_ message: WKScriptMessage) -> Bool {
        message.frameInfo.isMainFrame && own(message.frameInfo.securityOrigin)
            && message.frameInfo.request.url.map(local) == true
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard trusted(message), let body = message.body as? [String: Any], body["version"] as? Int == 1 else { return }
        contract = 1
        pageVersion = body["kit"] as? String
        if let link = body["link"] as? String, let address = URL(string: link) { return external(address) }
        if let error = body["error"] as? String {
            if error == "offline" && !busy { return retryPage() }
            if checking { errors.append(["reading", "offline", "adapter", "session"].contains(error) ? error : "page") }
            if error == "page" { return }
            busy = false
            if checking { report(error == "session" ? false : nil) }
            return
        }
        cancelRetry()
        updateBadge(body["badge"] as? Int)
        guard let valid = body["canAnswer"] as? Bool, busy else { return }
        busy = false
        if checking {
            // Let WebKit commit a just-created session before terminating the web process.
            DispatchQueue.main.asyncAfter(deadline: .now() + (renewed ? 1 : 0)) {
                self.report(valid, title: body["title"] as? String)
            }
        }
    }

    func webView(_ view: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        if (error as NSError).code != NSURLErrorCancelled { failed("connection") }
    }

    func webView(_ view: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        if (error as NSError).code != NSURLErrorCancelled { failed("loading") }
    }

    func webViewWebContentProcessDidTerminate(_ view: WKWebView) { failed("webview") }
}

// Reply to the requesting page only. No navigation, script interpolation or saved code.
extension Desk: WKScriptMessageHandlerWithReply {
    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler: @escaping (Any?, String?) -> Void) {
        guard trusted(message), message.name == "deskSignIn", message.body as? Int == 1 else {
            return replyHandler(nil, "refused")
        }
        renewed = true
        helper("code") { code in
            guard code.range(of: "^[a-zA-Z0-9_-]{43}$", options: .regularExpression) != nil else {
                return replyHandler(nil, "session")
            }
            replyHandler(code, nil)
        }
    }
}

let app = NSApplication.shared
app.setActivationPolicy(checking ? .prohibited : .regular)
let desk = Desk()
app.delegate = desk
app.run()

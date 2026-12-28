import AppKit
import WebKit

let checking = CommandLine.arguments.contains("--check")
let bundle = Bundle.main
let info = bundle.infoDictionary!
let name = info["CFBundleName"] as! String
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

// The code travels only from the helper's stdout to the local WebView.
func helper(_ action: String, then: @escaping (String) -> Void) {
    let process = Process(), output = Pipe()
    process.executableURL = URL(fileURLWithPath: info["DeskPython"] as! String)
    process.currentDirectoryURL = resources
    process.arguments = ["-IB", resources.appendingPathComponent("connect.py").path, action]
    process.standardOutput = output
    process.standardError = FileHandle.nullDevice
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
    var writable = false
    var resumePage = false
    var errors = [String]()
    var badge = 0
    var retry: Timer?
    var deadline: Timer?

    func applicationDidFinishLaunching(_ notification: Notification) {
        let config = WKWebViewConfiguration()
        let script = try! String(contentsOf: resources.appendingPathComponent("page.js"), encoding: .utf8)
        config.userContentController.addUserScript(WKUserScript(source: script, injectionTime: .atDocumentStart, forMainFrameOnly: true))
        config.userContentController.add(self, name: "desk")
        web = WKWebView(frame: NSRect(x: 0, y: 0, width: 1200, height: 800), configuration: config)
        web.underPageBackgroundColor = dark
        web.navigationDelegate = self
        if !checking {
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
            show()
        }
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

    @objc func connect() {
        guard !busy else { return }
        retry?.invalidate()
        busy = true
        deadline = Timer.scheduledTimer(withTimeInterval: 55, repeats: false) { _ in self.failed("timeout") }
        renewed = false
        helper("probe") { status in
            guard ["ready", "readonly"].contains(status) else { return self.failed("service") }
            self.writable = status == "ready"
            if self.resumePage {
                self.resumePage = false
                self.deadline?.invalidate()
                self.busy = false
                self.window.contentView = self.web
                self.web.evaluateJavaScript("refresh(); void 0")
                return
            }
            self.web.load(URLRequest(url: URL(string: origin + "/index.html?load=" + UUID().uuidString)!))
        }
    }

    func failed(_ message: String) {
        deadline?.invalidate()
        busy = false
        if checking {
            errors.append(message)
            report(false)
        } else {
            outage()
            retry?.invalidate()
            retry = Timer.scheduledTimer(withTimeInterval: 5, repeats: false) { _ in self.connect() }
        }
    }

    func report(_ canAnswer: Bool, title: String? = nil) {
        let result: [String: Any] = ["title": title ?? web.title ?? "", "can_answer": canAnswer, "errors": errors,
            "elapsed_ms": Int((ProcessInfo.processInfo.systemUptime - started) * 1000), "badge": badge, "renewed": renewed]
        print(String(data: try! JSONSerialization.data(withJSONObject: result), encoding: .utf8)!)
        exit(errors.isEmpty ? 0 : 1)
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, own(message.frameInfo.securityOrigin),
              let url = message.frameInfo.request.url, local(url),
              let body = message.body as? [String: Any] else { return }
        if let link = body["link"] as? String, let address = URL(string: link) { return external(address) }
        if body["error"] != nil {
            if checking { errors.append("page") }
            return
        }
        if body["disconnected"] != nil && !checking && !busy {
            resumePage = true
            return failed("connection")
        }
        if body["offline"] != nil { return failed("reading") }
        if let count = body["badge"] as? Int {
            badge = count
            if !checking { NSApp.dockTile.badgeLabel = count > 0 ? String(count) : nil }
        }
        guard let valid = body["session"] as? Bool else { return }
        if writable && !valid {
            if renewed { return failed("session") }
            renewed = true
            helper("code") { code in
                guard code.range(of: "^[a-zA-Z0-9_-]{43}$", options: .regularExpression) != nil else {
                    return self.failed("session")
                }
                self.web.load(URLRequest(url: URL(string: origin + "/#" + code)!))
            }
        } else {
            deadline?.invalidate()
            busy = false
            if checking { report(valid, title: body["title"] as? String) }
            else { window.contentView = web; window.makeFirstResponder(web) }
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

let app = NSApplication.shared
app.setActivationPolicy(checking ? .prohibited : .regular)
let desk = Desk()
app.delegate = desk
app.run()

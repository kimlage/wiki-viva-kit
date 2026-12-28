import AppKit
import WebKit

extension Desk {
    func external(_ url: URL) {
        guard !checking else { return }
        let workspace = NSWorkspace.shared
        let destination = Destination.forURL(url)
        switch destination {
        case .browser:
            let process = Process(), input = Pipe()
            process.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
            process.arguments = ["-l", "JavaScript", resources.appendingPathComponent("browser.js").path]
            process.standardInput = input
            process.standardError = FileHandle.nullDevice
            DispatchQueue.global().async {
                do {
                    try process.run()
                    try input.fileHandleForWriting.write(contentsOf: Data(url.absoluteString.utf8))
                    try input.fileHandleForWriting.close()
                    process.waitUntilExit()
                    if process.terminationStatus == 0 { return }
                    let denied = process.terminationStatus == 77
                    DispatchQueue.main.async { self.warning(denied) }
                } catch {
                    DispatchQueue.main.async { self.warning() }
                }
            }
        case .system:
            if !workspace.open(url) { warning() }
        case .reveal:
            workspace.activateFileViewerSelecting([url])
        case .preview, .player, .text:
            // Never hand an untrusted document to a default handler that might run it.
            let viewer = destination == .preview ? "Preview" : destination == .player ? "QuickTime Player" : "TextEdit"
            let application = URL(fileURLWithPath: "/System/Applications/\(viewer).app")
            workspace.open([URL(fileURLWithPath: url.path)], withApplicationAt: application, configuration: .init()) { _, error in
                if error != nil { DispatchQueue.main.async { self.warning() } }
            }
        case .refuse: warning()
        }
    }

    func warning(_ denied: Bool = false) {
        let alert = NSAlert()
        alert.messageText = words("This link could not be opened.", "No se pudo abrir el enlace.", "Não foi possível abrir o link.")
        if denied {
            alert.informativeText = words(
                "Allow browser control in System Settings → Privacy & Security → Automation.",
                "Permite controlar el navegador en Ajustes del Sistema → Privacidad y seguridad → Automatización.",
                "Permita controlar o navegador em Ajustes do Sistema → Privacidade e Segurança → Automação.")
        }
        alert.beginSheetModal(for: window)
    }

    func webView(_ view: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = action.request.url else { return decisionHandler(.cancel) }
        if action.targetFrame?.isMainFrame == true && local(url) { return decisionHandler(.allow) }
        decisionHandler(.cancel)
        let source = action.sourceFrame
        guard source.isMainFrame, own(source.securityOrigin),
              action.navigationType == .linkActivated || url.scheme == "t3code" else { return }
        external(url)
    }
}

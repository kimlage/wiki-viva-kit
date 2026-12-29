import AppKit

func words(_ en: String, _ es: String, _ pt: String) -> String {
    switch info["DeskLanguage"] as? String {
    case "es": return es
    case "pt": return pt
    default: return en
    }
}

extension Desk {
    func menus() {
        let main = NSMenu()
        func menu(_ title: String) -> NSMenu {
            let item = main.addItem(withTitle: title, action: nil, keyEquivalent: "")
            let menu = NSMenu(title: title)
            item.submenu = menu
            return menu
        }
        let app = menu(name)
        app.addItem(withTitle: words("About ", "Acerca de ", "Sobre ") + name,
                    action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        app.addItem(.separator())
        app.addItem(withTitle: words("Hide ", "Ocultar ", "Ocultar ") + name, action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        app.addItem(withTitle: words("Quit ", "Salir de ", "Sair de ") + name, action: #selector(NSApp.terminate(_:)), keyEquivalent: "q")
        let edit = menu(words("Edit", "Editar", "Editar"))
        for (title, key, selector) in [
            (words("Undo", "Deshacer", "Desfazer"), "z", "undo:"),
            (words("Cut", "Cortar", "Recortar"), "x", "cut:"),
            (words("Copy", "Copiar", "Copiar"), "c", "copy:"),
            (words("Paste", "Pegar", "Colar"), "v", "paste:"),
            (words("Select All", "Seleccionar todo", "Selecionar tudo"), "a", "selectAll:")
        ] {
            edit.addItem(withTitle: title, action: Selector(selector), keyEquivalent: key)
        }
        let view = menu(words("View", "Ver", "Visualizar"))
        for (title, key, selector) in [
            (words("Reload", "Recargar", "Recarregar"), "r", #selector(connect)),
            (words("Back", "Atrás", "Voltar"), "[", #selector(back)),
            (words("Zoom In", "Ampliar", "Ampliar"), "+", #selector(zoomIn)),
            (words("Zoom Out", "Reducir", "Reduzir"), "-", #selector(zoomOut)),
            (words("Actual Size", "Tamaño real", "Tamanho real"), "0", #selector(resetZoom))
        ] {
            view.addItem(withTitle: title, action: selector, keyEquivalent: key).target = self
        }
        view.addItem(withTitle: words("Minimize", "Minimizar", "Minimizar"), action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        view.addItem(withTitle: words("Close", "Cerrar", "Fechar"), action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        NSApp.mainMenu = main
    }

    func outage(_ problem: String) {
        let text = NSTextField(wrappingLabelWithString: problem == "reinstall" ? words(
            "Reinstall with wiki desk --install.", "Reinstala con wiki desk --install.", "Instale de novo com wiki desk --install.")
            : problem == "port_in_use" ? words(
            "Port \(port) is in use by another service.", "Otro servicio usa el puerto \(port).", "Outro serviço usa a porta \(port).") : words(
            "The desk is unavailable. Trying again…", "La Mesa no responde. Reconectando…", "A Central não responde. Tentando de novo…"))
        text.font = .systemFont(ofSize: 18, weight: .medium)
        text.alignment = .center
        let retry = NSButton(title: words("Try again", "Reintentar", "Tentar de novo"), target: self, action: #selector(connect))
        retry.keyEquivalent = "\r"
        let stack = NSStackView(views: [text, retry])
        stack.orientation = .vertical
        stack.spacing = 18
        let panel = NSView(frame: web.frame)
        stack.translatesAutoresizingMaskIntoConstraints = false
        panel.addSubview(stack)
        NSLayoutConstraint.activate([stack.centerXAnchor.constraint(equalTo: panel.centerXAnchor),
                                     stack.centerYAnchor.constraint(equalTo: panel.centerYAnchor)])
        window.contentView = panel
    }

    @objc func wake() {
        if window.contentView !== web { connect(); return }
        guard contract == 1 else { return }
        // Refresh in place so an answer being typed survives sleep.
        web.evaluateJavaScript("window.wikiVivaDesk?.wake?.(); void 0")
    }

    @objc func back() { if web.canGoBack { web.goBack() } }
    @objc func zoomIn() { web.pageZoom = min(2, web.pageZoom + 0.1) }
    @objc func zoomOut() { web.pageZoom = max(0.6, web.pageZoom - 0.1) }
    @objc func resetZoom() { web.pageZoom = 1 }
}

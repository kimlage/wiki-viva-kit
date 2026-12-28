import Foundation

enum Destination: String {
    case browser, system, preview, player, text, reveal, refuse

    static func forURL(_ url: URL) -> Self {
        guard url.user == nil, url.password == nil else { return .refuse }
        switch url.scheme?.lowercased() {
        case "https": return (url.host ?? "").isEmpty ? .refuse : .browser
        case "tel", "mailto": return .system
        case "t3code": return (url.host ?? "").isEmpty ? .refuse : .system
        case "file":
            guard ["", "localhost"].contains(url.host ?? ""), url.port == nil,
                  url.path.hasPrefix("/"), !url.path.hasPrefix("//") else { return .refuse }
            let file = URL(fileURLWithPath: url.path)
            guard let values = try? file.resourceValues(forKeys: [.isRegularFileKey, .isAliasFileKey, .isExecutableKey, .isSymbolicLinkKey]),
                  values.isRegularFile == true, values.isAliasFile != true, values.isSymbolicLink != true,
                  values.isExecutable != true, file.resolvingSymlinksInPath().path == file.path else { return .reveal }
            switch file.pathExtension.lowercased() {
            case "pdf", "jpg", "jpeg", "heic", "png", "gif", "webp", "tif", "tiff": return .preview
            case "mov", "mp4", "m4v", "mp3", "wav", "m4a", "aac", "aiff": return .player
            case "txt", "md", "markdown": return .text
            default: return .reveal
            }
        default: return .refuse
        }
    }
}

import AppKit
import ApplicationServices

struct InputFailure: Error {
    let message: String
    init(_ message: String) { self.message = message }
}

func attribute(_ item: AXUIElement, _ key: String) -> CFTypeRef? {
    var result: CFTypeRef?
    let status = AXUIElementCopyAttributeValue(item, key as CFString, &result)
    return status == .success ? result : nil
}

func children(_ item: AXUIElement, _ key: String = "AXChildren") -> [AXUIElement] {
    attribute(item, key) as? [AXUIElement] ?? []
}

// Only visit the selected application's windows and menus. Avoid walking the
// system-wide tree or depending on the screen coordinates of the launcher.
func descendants(_ roots: [AXUIElement]) -> [AXUIElement] {
    var queue = roots
    var cursor = 0
    while cursor < queue.count && cursor < 400 {
        queue.append(contentsOf: children(queue[cursor]))
        cursor += 1
    }
    return Array(queue.prefix(400))
}

func element(_ root: AXUIElement, _ key: String) -> AXUIElement? {
    guard let value = attribute(root, key), CFGetTypeID(value) == AXUIElementGetTypeID()
    else { return nil }
    return (value as! AXUIElement)
}

struct Composer {
    let process: NSRunningApplication
    let application: AXUIElement

    init() throws {
        guard AXIsProcessTrusted() else {
            throw InputFailure("Allow Accessibility for your terminal or agent host in System Settings, then reopen it.")
        }
        let matches = NSRunningApplication.runningApplications(withBundleIdentifier: "com.openai.sky.dive")
        guard matches.count == 1, let app = matches.first else {
            throw InputFailure("Open one Skydive session from ChatGPT and complete its setup.")
        }
        process = app
        application = AXUIElementCreateApplication(app.processIdentifier)
        AXUIElementSetMessagingTimeout(application, 1.5)
    }

    func owns(_ item: AXUIElement) -> Bool {
        var owner: pid_t = 0
        return !process.isTerminated && AXUIElementGetPid(item, &owner) == .success
            && owner == process.processIdentifier
    }

    func sessionMenu() throws -> [AXUIElement] {
        guard let menu = element(application, "AXMenuBar"),
              let session = children(menu).first(where: { attribute($0, "AXTitle") as? String == "Session" })
        else { throw InputFailure("Cannot find Skydive's Session menu. The Mac helper expects English labels.") }
        let items = descendants(children(session))
        guard let stop = items.first(where: { attribute($0, "AXTitle") as? String == "Stop Skydive" }),
              let active = attribute(stop, "AXEnabled") as? Bool else {
            throw InputFailure("Cannot determine whether Skydive is idle.")
        }
        if active { throw InputFailure("Skydive is active. Wait for it to finish.") }
        return items
    }

    // Some versions expose the editor through a hit test on the launcher only.
    func launcherContent(_ launcher: AXUIElement) -> AXUIElement? {
        guard let position = attribute(launcher, "AXPosition"),
              let size = attribute(launcher, "AXSize"),
              CFGetTypeID(position) == AXValueGetTypeID(), CFGetTypeID(size) == AXValueGetTypeID()
        else { return nil }
        var origin = CGPoint.zero
        var extent = CGSize.zero
        guard AXValueGetValue(position as! AXValue, .cgPoint, &origin),
              AXValueGetValue(size as! AXValue, .cgSize, &extent),
              extent.width > 0, extent.height > 0 else { return nil }
        let frame = CGRect(origin: origin, size: extent)
        var hit: AXUIElement?
        guard AXUIElementCopyElementAtPosition(application, Float(frame.midX), Float(frame.midY), &hit) == .success,
              let found = hit, owns(found) else { return nil }
        return found
    }

    func editor(afterReturn: Bool = false) throws -> AXUIElement? {
        let windows = children(application, "AXWindows")
        let nodes = descendants(windows)
        if nodes.contains(where: { attribute($0, "AXDescription") as? String == "Working" }) {
            if afterReturn { return nil }
            throw InputFailure("Skydive is working. Wait for it to finish.")
        }
        func matches(_ node: AXUIElement) -> Bool {
            attribute(node, "AXRole") as? String == "AXTextArea"
                && attribute(node, "AXDescription") as? String == "Instructions" && owns(node)
        }
        var candidates = nodes.filter(matches)
        if candidates.isEmpty {
            for window in windows where attribute(window, "AXTitle") as? String == "Skydive Launcher" {
                if let hit = launcherContent(window) {
                    candidates.append(contentsOf: descendants([hit]).filter(matches))
                }
            }
        }
        guard candidates.count <= 1 else { throw InputFailure("Multiple Instructions fields are visible.") }
        return candidates.first
    }

    func check(_ field: AXUIElement, expected: String, focused: Bool) throws {
        guard owns(field), attribute(field, "AXEnabled") as? Bool != false,
              let value = attribute(field, "AXValue") as? String else {
            throw InputFailure("Cannot read the Instructions field.")
        }
        guard value.utf8.elementsEqual(expected.utf8) else {
            throw InputFailure(expected.isEmpty ? "Skydive already has a draft." : "Draft mismatch. Return was not sent.")
        }
        if focused && attribute(field, "AXFocused") as? Bool != true {
            throw InputFailure("The Instructions field lost focus. Check the draft.")
        }
    }

    func readyField(inspectOnly: Bool) throws -> AXUIElement? {
        let menu = try sessionMenu()
        if let field = try editor() {
            try check(field, expected: "", focused: false)
            return field
        }
        guard let show = menu.first(where: { attribute($0, "AXTitle") as? String == "Show Composer" }),
              attribute(show, "AXEnabled") as? Bool == true else {
            throw InputFailure("Open Control computer in Skydive to expose the Instructions field.")
        }
        if inspectOnly { return nil }
        guard AXUIElementPerformAction(show, "AXPress" as CFString) == .success else {
            throw InputFailure("Could not open the Skydive composer.")
        }
        for _ in 0..<35 {
            Thread.sleep(forTimeInterval: 0.1)
            if let field = try editor() {
                try check(field, expected: "", focused: false)
                return field
            }
        }
        throw InputFailure("The Instructions field did not appear.")
    }

    func key(_ code: CGKeyCode, text: [UniChar] = []) throws {
        guard !process.isTerminated,
              let down = CGEvent(keyboardEventSource: nil, virtualKey: code, keyDown: true),
              let up = CGEvent(keyboardEventSource: nil, virtualKey: code, keyDown: false)
        else { throw InputFailure("Could not create keyboard events for Skydive.") }
        down.flags = []
        up.flags = []
        if !text.isEmpty {
            text.withUnsafeBufferPointer { buffer in
                down.keyboardSetUnicodeString(stringLength: buffer.count, unicodeString: buffer.baseAddress!)
            }
        }
        down.postToPid(process.processIdentifier)
        up.postToPid(process.processIdentifier)
    }

    func write(_ text: String, draft: Bool) throws {
        guard let field = try readyField(inspectOnly: false) else { throw InputFailure("No editor.") }
        if attribute(field, "AXFocused") as? Bool != true {
            AXUIElementSetAttributeValue(field, "AXFocused" as CFString, kCFBooleanTrue)
            Thread.sleep(forTimeInterval: 0.25)
        }
        _ = try sessionMenu()
        try check(field, expected: "", focused: true)
        // Split on Unicode scalar boundaries. Each targeted event carries
        // at most 16 UTF-16 code units, including surrogate pairs.
        var chunk = [UniChar]()
        func flush() throws {
            guard !chunk.isEmpty else { return }
            guard owns(field), attribute(field, "AXFocused") as? Bool == true else {
                throw InputFailure("Skydive lost focus during entry. Check its draft.")
            }
            try key(0, text: chunk)
            chunk.removeAll(keepingCapacity: true)
            Thread.sleep(forTimeInterval: 0.03)
        }
        for scalar in text.unicodeScalars {
            let units = String(scalar).utf16
            if chunk.count + units.count > 16 { try flush() }
            chunk.append(contentsOf: units)
        }
        try flush()
        Thread.sleep(forTimeInterval: 0.2)
        _ = try sessionMenu()
        guard let current = try editor(), CFEqual(current, field) else {
            throw InputFailure("The editor changed. Check the draft before retrying.")
        }
        try check(current, expected: text, focused: true)
        if draft { return }
        try key(36) // Return
        for _ in 0..<25 {
            Thread.sleep(forTimeInterval: 0.12)
            if process.isTerminated { break }
            if attribute(current, "AXValue") as? String == "" { return }
            if try editor(afterReturn: true) == nil { return }
        }
        throw InputFailure("Return was sent but the editor did not clear. Inspect Skydive before retrying.")
    }
}

do {
    let action = CommandLine.arguments.dropFirst().first
    let composer = try Composer()
    if action == "status" {
        let field = try composer.readyField(inspectOnly: true)
        print(field == nil ? "Skydive can open the composer." : "Skydive is idle and the Instructions field is empty.")
    } else {
        guard action == "send" || action == "draft",
              let text = String(data: FileHandle.standardInput.readDataToEndOfFile(), encoding: .utf8),
              !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            throw InputFailure("Expected an instruction on standard input.")
        }
        try composer.write(text, draft: action == "draft")
    }
} catch {
    let message = (error as? InputFailure)?.message ?? error.localizedDescription
    FileHandle.standardError.write(Data((message + "\n").utf8))
    exit(1)
}

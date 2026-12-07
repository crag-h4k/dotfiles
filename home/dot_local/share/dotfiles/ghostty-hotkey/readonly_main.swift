// ~/.local/share/dotfiles/ghostty-hotkey/main.swift
// Source: home/dot_local/share/dotfiles/ghostty-hotkey/readonly_main.swift
//
// Carbon fallback for the quick-terminal hotkey on macOS. ~/.local/bin/ghostty-hotkey
// builds this file with the Command Line Tools and runs it as a login agent.
//
// Ghostty's `global:` keybinds read keys through an event tap. While any app
// holds Secure Input, which a browser does whenever a password field has focus,
// macOS feeds no keys to any event tap, so Cmd+` silently does nothing. A hotkey
// registered with Carbon's RegisterEventHotKey still fires.
//
// Ghostty's tap sees a key before Carbon does and swallows the presses it acts
// on, so this hotkey only gets what the tap missed: presses during Secure Input,
// presses while Ghostty is frontmost (its tap leaves those to the focused
// window, and the Carbon hotkey takes them first), and presses while Ghostty is
// not running. It toggles the dropdown with Ghostty's own AppleScript action.
//
// Keep the chord in step with `keybind = global:cmd+grave_accent=...` in
// home/dot_config/ghostty/config.tmpl.

import AppKit
import Carbon

let ghosttyID = "com.mitchellh.ghostty"
let hotKeyCode = UInt32(kVK_ANSI_Grave)
let hotKeyModifiers = UInt32(cmdKey)

let stamp = DateFormatter()
stamp.dateFormat = "HH:mm:ss.SSS"

func log(_ message: String) {
    FileHandle.standardOutput.write(Data("\(stamp.string(from: Date())) \(message)\n".utf8))
}

// toggle_quick_terminal acts on the whole app, so any terminal will do as the
// target. Ghostty has no terminal until a window or the dropdown has opened;
// the wrapper starts it at login and Ghostty's own keybind opens the first one.
let toggle = NSAppleScript(source: """
    tell application id "\(ghosttyID)" to perform action "toggle_quick_terminal" on terminal 1
    """)!

func startGhostty() {
    guard let url = NSWorkspace.shared.urlForApplication(withBundleIdentifier: ghosttyID) else {
        log("Ghostty is not installed")
        return
    }
    let configuration = NSWorkspace.OpenConfiguration()
    configuration.activates = false
    configuration.arguments = ["--initial-window=false"]
    NSWorkspace.shared.openApplication(at: url, configuration: configuration) { _, error in
        if let error {
            log("could not start Ghostty: \(error.localizedDescription)")
        }
    }
}

func hotKeyPressed() {
    let secureInput = IsSecureEventInputEnabled() ? "on" : "off"
    if NSRunningApplication.runningApplications(withBundleIdentifier: ghosttyID).isEmpty {
        log("Ghostty was not running; starting it without a window, press again for the dropdown")
        startGhostty()
        return
    }
    let started = Date()
    var error: NSDictionary?
    toggle.executeAndReturnError(&error)
    let elapsed = Int(Date().timeIntervalSince(started) * 1000)
    if let error {
        let message = error[NSAppleScript.errorMessage] as? String ?? "\(error)"
        let number = error[NSAppleScript.errorNumber] as? Int ?? 0
        // -1743: the Automation permission was denied.
        let hint = number == -1743
            ? " (allow it under System Settings > Privacy & Security > Automation)" : ""
        log("toggle failed after \(elapsed) ms: \(message)\(hint)")
    } else {
        log("toggled the quick terminal in \(elapsed) ms, secure input \(secureInput)")
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.prohibited)

var pressedSpec = EventTypeSpec(
    eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
let installed = InstallEventHandler(GetApplicationEventTarget(), { _, _, _ in
    hotKeyPressed()
    return noErr
}, 1, &pressedSpec, nil, nil)

var hotKey: EventHotKeyRef?
let registered = installed == noErr ? RegisterEventHotKey(
    hotKeyCode, hotKeyModifiers,
    EventHotKeyID(signature: OSType(0x4748_4b59), id: 1),  // "GHKY"
    GetApplicationEventTarget(), 0, &hotKey) : installed

guard registered == noErr else {
    // Another app holds the chord. Exit cleanly so launchd does not restart a
    // helper that can never register; Ghostty's own keybind keeps working.
    log("could not register Cmd+` (status \(registered)); Carbon fallback off")
    exit(0)
}

log("ghostty-hotkey started: Cmd+` registered")
app.run()

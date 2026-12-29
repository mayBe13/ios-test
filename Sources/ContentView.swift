import SwiftUI
import UIKit

// 只干一件事：证明「GitHub Actions 出包 → Windows 免费 Apple ID 签装 → 手机上能打开」
// 这条管道通，并且重签之后沙盒数据还在。

struct ContentView: View {
    private let docURL: URL
    private let launchCount: Int
    private let firstSeen: String
    private let currentIDFV: String
    private let storedIDFV: String

    @State private var logLines: [String] = []
    @State private var copied = false

    init() {
        let doc = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
        docURL = doc

        let marker = doc.appendingPathComponent("first-run.txt")
        if let text = try? String(contentsOf: marker, encoding: .utf8) {
            firstSeen = text.trimmingCharacters(in: .whitespacesAndNewlines)
        } else {
            let now = ISO8601DateFormatter().string(from: Date())
            _ = try? now.write(to: marker, atomically: true, encoding: .utf8)
            firstSeen = now
        }

        let defaults = UserDefaults.standard
        let count = defaults.integer(forKey: "test.launchCount") + 1
        defaults.set(count, forKey: "test.launchCount")
        launchCount = count

        // 第二个证人：IDFV 只在「本厂商所有 App 都被卸载干净」时才会变。
        // 覆盖安装（重签）不变，卸载重装会变 —— 和 first-run.txt 互相印证。
        let idfv = UIDevice.current.identifierForVendor?.uuidString ?? "unknown"
        currentIDFV = idfv
        let idfvFile = doc.appendingPathComponent("idfv.txt")
        if let stored = try? String(contentsOf: idfvFile, encoding: .utf8) {
            storedIDFV = stored.trimmingCharacters(in: .whitespacesAndNewlines)
        } else {
            _ = try? idfv.write(to: idfvFile, atomically: true, encoding: .utf8)
            storedIDFV = idfv
        }
    }

    var body: some View {
        NavigationStack {
            List {
                Section("构建") {
                    row("名称", Bundle.main.infoDictionary?["CFBundleDisplayName"] as? String ?? "-")
                    row("版本", "\(info("CFBundleShortVersionString")) (\(info("CFBundleVersion")))")
                    row("bundle id", Bundle.main.bundleIdentifier ?? "-")
                    row("构建标识", buildLabel)
                }

                Section("运行") {
                    row("启动次数", "\(launchCount)")
                    row("首次运行", firstSeen)
                    row("设备", deviceLine)
                    row("IDFV", String(currentIDFV.prefix(8)))
                    row("IDFV 变化", currentIDFV == storedIDFV ? "未变（覆盖安装）" : "已变（卸载重装）")
                }

                Section("沙盒") {
                    Text(docURL.path)
                        .font(.caption.monospaced())
                        .textSelection(.enabled)
                }

                Section("持久化") {
                    Button("写一条带时间戳的记录") { appendLog() }
                    if logLines.isEmpty {
                        Text("还没有记录")
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                    } else {
                        ForEach(logLines, id: \.self) { line in
                            Text(line).font(.caption.monospaced())
                        }
                    }
                    Text("重签后这些记录还在 = 覆盖安装，数据安全；空了 = 被卸载重装。")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
            }
            .navigationTitle("iOS Test")
            .onAppear { loadLog() }
            .toolbar {
                ToolbarItem(placement: .navigationBarTrailing) {
                    Button(copied ? "已复制" : "复制") { copyAll() }
                }
            }
        }
    }

    private var buildLabel: String {
        "\(info("KSCommit")) · build \(info("CFBundleVersion"))"
    }

    private var deviceLine: String {
        let device = UIDevice.current
        return "\(device.model) · iOS \(device.systemVersion)"
    }

    private func info(_ key: String) -> String {
        Bundle.main.infoDictionary?[key] as? String ?? "-"
    }

    @ViewBuilder
    private func row(_ key: String, _ value: String) -> some View {
        HStack(alignment: .top) {
            Text(key).foregroundStyle(.secondary)
            Spacer(minLength: 12)
            Text(value)
                .font(.subheadline.monospaced())
                .multilineTextAlignment(.trailing)
                .textSelection(.enabled)
        }
        .font(.subheadline)
    }

    private func appendLog() {
        let path = docURL.appendingPathComponent("run-log.txt")
        let line = ISO8601DateFormatter().string(from: Date()) + "  第 \(launchCount) 次启动"
        var content = (try? String(contentsOf: path, encoding: .utf8)) ?? ""
        content += line + "\n"
        _ = try? content.write(to: path, atomically: true, encoding: .utf8)
        loadLog()
    }

    private func loadLog() {
        let path = docURL.appendingPathComponent("run-log.txt")
        let text = (try? String(contentsOf: path, encoding: .utf8)) ?? ""
        logLines = text.split(separator: "\n").suffix(6).map { String($0) }
    }

    private func copyAll() {
        let body = """
        bundle: \(Bundle.main.bundleIdentifier ?? "-")
        build: \(buildLabel)
        版本: \(info("CFBundleShortVersionString")) (\(info("CFBundleVersion")))
        启动次数: \(launchCount)
        首次运行: \(firstSeen)
        IDFV: \(String(currentIDFV.prefix(8))) (\(currentIDFV == storedIDFV ? "未变" : "已变"))
        设备: \(deviceLine)
        沙盒: \(docURL.path)
        记录:
        \(logLines.joined(separator: "\n"))
        """
        UIPasteboard.general.string = body
        copied = true
    }
}

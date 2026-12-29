# iOS Test

一个故意做得很小的 App。它只回答一个问题：

> **我写的 App，能不能装到自己的 iPhone 16 Pro 上，并且一直用下去（不花 $99）？**

不涉及任何系统移植。就是一个能显示自己版本、能把数据存进沙盒、能被反复重签重装的壳。
同时，仓库本身被做成了「一个仓库出多个 app」的样子：第二个想写的 App 用一条命令就能起骨架。

---

## 当前状态（v0.11，2026-12-29）

| 环节 | 状态 |
| --- | --- |
| Swift 编译 | ✅ CI 多次全绿；`52479807004`（build 14）验了界面签名节，多 app 改造后再次全绿 |
| 未签名 IPA | ✅ 已产出、已本地逐项校验（14/14），匿名可下（GitHub Release 直链） |
| Windows 侧驱动 | ✅ Apple Devices `1.1795.14600.0`（微软商店，用户级） |
| Windows 侧签名工具 | ✅ Sideloadly `%LOCALAPPDATA%\Sideloadly\sideloadly.exe`；iloader `%LOCALAPPDATA%\iloader\iloader.exe` |
| 自动续签方案 | ✅ 定为 SideStore + LocalDevVPN + iloader，步骤见 `续签与自刷新方案.md` |
| 多 app 骨架 | ✅ 源码按 `Sources/<Target>/`、plist 按 target 分文件、CI 用 matrix 出包，`tools/new_app.py` 一键生成 |
| 装机 | ⏸ 卡在硬件：这台机器只有 USB-A 口，没有 USB-C，缺一根 A 转 C 线 |

`KSCommit` / `CFBundleVersion` 的真实性由 CI 的「验包」步骤把守：它不只要求「不是占位值」，而是要求 **`KSCommit` 逐字等于本次提交的短哈希、`CFBundleVersion` 逐字等于本次 run number**，对不上就直接失败。「验架构」再断言产物含 arm64、`MinimumOSVersion` 等于 16.0。每个 Release 附带 `.ipa.sha256`，notes 里也写了哈希与 commit。

构建标识不再靠改共享 plist 注入，而是：plist 里写 `$(KSCOMMIT)`，CI 用 `xcodebuild KSCOMMIT=<short sha>` 传进去。这样多个 target 各自一个 plist 也不会互相踩。

---

## 一个仓库多个 app

目录规矩（`tools/preflight.py` 会强制核对，跑歪就报 FAIL）：

| 东西 | 位置 |
| --- | --- |
| 源码 | `Sources/<Target>/*.swift`（每个 target 自己一份，恰好一个 `@main`） |
| plist | `Resources/<Target>/Info.plist`（IOSTest 是历史位置 `Resources/Info.plist`） |
| 工程 | `project.yml` 里一个 `targets.<Target>` 块，插在 `# --- 新 target 加在这一行之前 ---` 前面 |
| CI | `ios-build.yml` 的 `matrix.include` 里一行 `target` + `bundle_id` |

新 app 一条命令：

```powershell
python tools\new_app.py Note com.truhc.note --display "笔记"
```

它会生成源码、plist、在 project.yml 和 workflow 里插入对应块，完了自动跑一遍预检。推上去 CI 就自动出 `Note-unsigned.ipa`。

骨架里的规矩只有一条：**第一版只依赖「能重建的数据」**（设置存 UserDefaults，沙盒内容丢了能重输）。因为「重签是覆盖安装还是卸载重装」这条还没在真机验证过，先不要把长期数据押在沙盒里。

配额要记住：免费 Apple ID 同时只能装 3 个 App（SideStore 占 1 个）、App ID 10 个/滚动 7 天、卸载不退名额。**建 target 不花钱，装才花钱**。

---

## 三条判定标准

装上去之后依次看三件事，全过就等于管道通了：

| # | 动作 | 通过的样子 |
| --- | --- | --- |
| 1 | 首次安装 | 桌面上出现「iOS Test」，点开能看到 bundle id 和「构建标识」 |
| 2 | 点「写一条带时间戳的记录」 | 列表里出现一行；杀掉 App 重开，那行还在 |
| 3 | 7 天后重新签装一次 | 打开后**首次运行时间没变、记录还在、启动次数继续累加** |

「构建标识」是 `commit 短哈希 · build N`，**手机上显示哪一行，就说明装的是哪一次 CI 的包**。

第 3 条有**两个独立证人**，两个都不动才算真通过：

- `first-run.txt` 里的首次运行时间（沙盒文件）
- **IDFV**：只在「本厂商所有 App 都被卸载干净」时才会变。覆盖安装不变，卸载重装必变。

界面上的「IDFV 变化」一行直接给结论，和首次运行时间互相印证——单个证据可能被解释成别的，两个一起对不上就基本能定性。

App 界面上还有一节「签名」，直接读包里 `embedded.mobileprovision` 的 `ExpirationDate`，显示「描述文件到期 / 还剩 N 天 N 小时」，未签名时显示「未签名（无描述文件）」。`copyAll()` 里也带这两行——**7 天倒计时从猜测变成可核对的字段**。于是第 3 条有了第三个证人：**到期时间应该往后跳**；相等（同一天内重签）算正常，倒退说明签成了更旧的描述文件，判 FAIL。

---

## 推之前先本地预检

这台机器编不了 Swift，但大部分 CI 失败跟 Swift 无关（名字对不上、plist 用错字段、路径写错、多 target 没对齐）。这些能在这里查完：

```powershell
python tools\preflight.py      # 逐个 target 验 project.yml / plist / workflow matrix 三处一致
python tools\structcheck.py    # 递归扫 Sources/：括号配平、三引号成对、有 import

# 下到 IPA 之后反过来验它（不装到手机上也能确认是不是真包）
python tools\verify_ipa.py IOSTest-unsigned.ipa --commit <短哈希> --build <N>
# 更严：连哈希一起核对（值抄 Release 的 .sha256 附件），能拦住下载被截断
python tools\verify_ipa.py IOSTest-unsigned.ipa --sha256 <64位哈希> --commit <短哈希>
```

装机后拿到的那段「复制」文本，也交给脚本判，不用肉眼比：

```powershell
python tools\check_result.py first.txt                                        # 单份：装机对不对
python tools\check_result.py --before before.txt --after after.txt             # 两份：数据丢没丢
python tools\check_result.py --selftest                                       # 四条合成样本自测
```

`check_result` 的对比模式查五件事：构建号变了、首次运行时间没变、IDFV 没变、启动次数累加、记录没变少；两份都带到期时间时再加一条「到期时间没倒退」。`--selftest` 用合成样本证它抓得住错：覆盖安装→PASS、卸载重装→FAIL、到期倒退→FAIL、同天重签相同→PASS（不误杀）。

`preflight` 对每个 target 查：文件齐全、YAML/plist 能解析、`PRODUCT_NAME == target`、`Sources/<Target>` 存在且恰好一个 `@main`、`INFOPLIST_FILE` 存在、plist 走构建设置而不是写死（bundle id / executable / `$(KSCOMMIT)`）、构建号走 `CURRENT_PROJECT_VERSION` 且有数字默认值、最低系统版本与 `deploymentTarget` 相等、workflow 的 matrix 与 target 一一对应且 bundle_id 不偏差。

`structcheck` 是补位：没 Swift 工具链也能抓括号不配平、三引号不成对这类「一编译就报错、肉眼看不出」的错。

`verify_ipa` 是另一端：结构、`Info.plist` 四个关键值、Mach-O 里到底有没有 arm64（出成 x86_64 就是模拟器包，装不上手机）。它不编译 Swift，只读 zip 里的东西。

## 怎么出包（这台 Windows 上编不了 iOS）

iOS App 必须 macOS + Xcode。没 Mac 就走 GitHub Actions 的免费 macOS runner：

1. 仓库 → Actions → `ios-unsigned-build` → 等跑完（约 3–8 分钟，macOS runner 有时排得久）。
2. 下载未签名 IPA：
   - **Release 直链（推荐，不用登录）**：`https://github.com/mayBe13/ios-test/releases/download/build-<N>/IOSTest-unsigned.ipa`
   - **永久地址**（永远指向最新 build，二维码里就是这条）：`https://github.com/mayBe13/ios-test/releases/latest/download/IOSTest-unsigned.ipa`
   - artifact `IOSTest-unsigned-ipa`（**需要登录**，匿名 API 拿 artifact 是 401）。

改了代码再 push 自动重出包；只改文档的提交也会重出一次（代码没变、构建号加一，字节数跟着变，属正常）。

## 怎么装机（免费 Apple ID，不花 $99）

一次性准备（本机已完成）：

- Microsoft Store 装 **Apple Devices**（或 iTunes），这是 Windows 跟 iPhone 说话的驱动。✅ 已装
- 签名工具 **Sideloadly**。✅ 已装在 `%LOCALAPPDATA%\Sideloadly\sideloadly.exe`（用户级，不需管理员）

> Sideloadly 官方下载的坑：安装包约 51,752,556 字节。直连国内网速可能只有 6 KB/s，很容易只拉到 544 KB 就断，残缺包双击报 `NSIS Error`。**先核对文件大小**，不够就是没下完。

步骤：

1. USB 连 iPhone（本机只有 USB-A 口，需要一根 **A 转 C** 线），手机上点「信任」。
2. 打开工具 → 登录 Apple ID（会往你其他设备发验证码）。
3. 把 `IOSTest-unsigned.ipa` 拖进去 → 开始。
4. 手机上：设置 → 通用 → VPN 与设备管理 → 信任开发者证书（**手机这时要联网**）。
5. iOS 16+ 必须开开发者模式：设置 → 隐私与安全性 → 开发者模式 → 打开 → 重启 → 确认。

跑起来之后点右上角「复制」，把那段文本贴回来判。沙盒文件也能在「文件」App 里看到：`我的 iPhone / iOS Test /`。

插线前可以先跑本机体检（工具、驱动、本地包是否最新）：

```powershell
pwsh -NoProfile -File tools\check_host.ps1          # 退出码 0 = 线一到就能装
pwsh -NoProfile -File tools\check_host.ps1 -SkipNet   # 没网时只查本地
```

---

## 免费账号的三条硬限制

| 项 | 值 |
| --- | --- |
| 描述文件有效期 | **7 天**，到期点开就闪退 |
| 同时安装 App | **3 个**（SideStore 自己占 1 个） |
| App ID 配额 | **10 个 / 滚动 7 天**，卸载不退名额 |

7 天到期不用每次插电脑：装 **SideStore**（fork 自 AltStore，在手机上自行刷新）。2026 年的标准做法是 Windows 侧用 **iloader** 完成首次安装并放配对文件，手机端配 **LocalDevVPN**（App Store 免费）在每次安装/刷新时保持连接。详细步骤见项目目录的 `续签与自刷新方案.md`。

---

## 下一步（等管道通了再谈）

1. 前两条过了 → 说明"自己写 App 装自己手机"这件事成立。
2. 第 3 条过 7 天还没测 → 等时间，先别动存储设计。
3. 管道稳定后再决定上层的执行层怎么做（解释器 / 原生移植 / 镜像），那是另一件事，不混在这一步。

> 附：早先那个 7 探针的版本在 git 历史里（`git show 32c1da6`）。

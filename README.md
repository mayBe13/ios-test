# iOS Test

一个故意做得很小的 App。它只回答一个问题：

> **我写的 App，能不能装到自己的 iPhone 16 Pro 上，并且一直用下去（不花 $99）？**

不涉及任何系统移植。就是一个能显示自己版本、能把数据存进沙盒、能被反复重签重装的壳。

---

## 当前状态（v0.10，2026-12-29）

| 环节 | 状态 |
| --- | --- |
| Swift 编译 | ✅ GitHub Actions 已多次全绿（`52454684799`、`52461654389`、`52473438471`、`52479807004`=build 14 含签名节） |
| 未签名 IPA | ✅ 已产出、已本地逐项校验（14/14），匿名可下（GitHub Release 直链） |
| Windows 侧驱动 | ✅ Apple Devices `1.1795.14600.0`（微软商店，用户级） |
| Windows 侧签名工具 | ✅ Sideloadly `%LOCALAPPDATA%\Sideloadly\sideloadly.exe`；iloader `%LOCALAPPDATA%\iloader\iloader.exe` |
| 自动续签方案 | ✅ 定为 SideStore + LocalDevVPN + iloader，步骤见 `续签与自刷新方案.md` |
| 装机 | ⏸ 卡在硬件：这台机器只有 USB-A 口，没有 USB-C，缺一根 A 转 C 线 |

`KSCommit` / `CFBundleVersion` 的真实性由 CI 的「验包」步骤把守：它不只要求「不是占位值」，而是要求 **`KSCommit` 逐字等于本次提交的短哈希、`CFBundleVersion` 逐字等于本次 run number**，对不上就直接失败。所以包里的版本标识一定对得上代码，不会出现「改了代码、装上去还显示旧版本」。

「验架构」再断言产物含 arm64、`MinimumOSVersion` 等于 16.0。

每个 Release 现在还附带 `IOSTest-unsigned.ipa.sha256`，notes 里也写了哈希与 commit。下载完先核对，别用半截文件（Sideloadly 那次 51 MB 只拉到 544 KB 的教训）。

---

## 三条判定标准

装上去之后依次看三件事，全过就等于管道通了：

| # | 动作 | 通过的样子 |
| --- | --- | --- |
| 1 | 首次安装 | 桌面上出现「iOS Test」，点开能看到 bundle id 和「构建标识」 |
| 2 | 点「写一条带时间戳的记录」 | 列表里出现一行；杀掉 App 重开，那行还在 |
| 3 | 7 天后重新签装一次 | 打开后**首次运行时间没变、记录还在、启动次数继续累加** |

「构建标识」是 `commit 短哈希 · build N`，CI 每次推代码自动写入（`plutil -replace KSCommit`），构建号取 `github.run_number`。**手机上显示哪一行，就说明装的是哪一次 CI 的包**，不用再手改常量、也不会认错版本。

第 3 条有**两个独立证人**，两个都不动才算真通过：

- `first-run.txt` 里的首次运行时间（沙盒文件）
- **IDFV**（`identifierForVendor`）：只在「本厂商所有 App 都被卸载干净」时才会变。覆盖安装不变，卸载重装必变。

界面上的「IDFV 变化」一行直接给结论，和首次运行时间互相印证——单个证据有可能被解释成别的，两个一起对不上就基本能定性。

第 3 条是真正要验证的东西：**重签到底是覆盖安装还是卸载重装。** 如果首次运行时间被重置，说明数据会丢，那后面无论放什么进沙盒都得改存储策略。这一条只有等时间过去才能测——所以先把前两条跑通，7 天后再看。

App 界面上还有一节「签名」，直接读包里 `embedded.mobileprovision` 的 `ExpirationDate`，显示「描述文件到期 / 还剩 N 天 N 小时」，没签名时显示「未签名（无描述文件）」。这行让「7 天倒计时」从猜测变成可核对的字段：`copyAll()` 里也带「描述文件到期」「描述文件剩余」两行。

所以第 3 条判「重签生效」有第三个证人：**到期时间应该往后跳**。相等（同一天内重签）算正常，倒退说明签成了更旧的描述文件，判 FAIL。

---

## 推之前先本地预检

这台机器编不了 Swift，但有一半的 CI 失败原因跟 Swift 无关（名字对不上、plist 用了旧字段、产物路径写错）。这些能在这里查完：

```powershell
python tools\preflight.py      # 29 项配置一致性
python tools\structcheck.py    # Swift 括号配平 / 三引号成对 / 有 import

# 下到 IPA 之后反过来验它（不装到手机上也能确认是不是真包）
python tools\verify_ipa.py IOSTest-unsigned.ipa --commit <短哈希> --build <N>
# 更严：连哈希一起核对（值抄 Release notes 或 .sha256 附件），能拦住下载被截断
python tools\verify_ipa.py IOSTest-unsigned.ipa --sha256 <64位哈希> --commit <短哈希>
```

装机后拿到的那段「复制」文本，也交给脚本判，不用肉眼比：

```powershell
python tools\check_result.py first.txt                                        # 单份：装机对不对
python tools\check_result.py --before before.txt --after after.txt             # 两份：数据丢没丢
python tools\check_result.py --selftest                                       # 四条合成样本自测
```

`check_result` 的对比模式查五件事：构建号变了、首次运行时间没变、IDFV 没变、启动次数累加、记录没变少；两份都带到期时间时再加一条「到期时间没倒退」。它自己的 `--selftest` 用合成样本证明这逻辑抓得住错：覆盖安装→PASS、卸载重装→FAIL、到期倒退→FAIL、同天重签相同→PASS（不误杀）。

`preflight` 检查 29 项：文件齐全、YAML/plist 能否解析、`PRODUCT_NAME` 与 target 与 `.app` 路径三者一致、workflow 的 `-project`/`-target` 与 project.yml 一致、`.ipa` 名在打包/哈希/artifact 三处唯一、plist 走构建设置而不是写死、构建号取自 CI 的 run number 且工程里有数字默认值、`KSCommit` 键存在且 CI 会覆盖、版本号纯数字、最低系统版本与 `deploymentTarget` 相等、全工程恰好一个 `@main`、`.gitignore` 覆盖 `build/` 和 `*.ipa`。

`structcheck` 是补位：这台机器没有 Swift 工具链，它至少能抓住括号不配平、三引号不成对这类「一编译就报错、但肉眼很难看出来」的错。

全 PASS 再 push，CI 那边就只剩真正的编译问题。

`verify_ipa` 是另一端：CI 把包打出来、甚至你下下来之后，用它在 Windows 上直接验——结构、`Info.plist` 四个关键值、以及 Mach-O 里到底有没有 arm64（出成 x86_64 的话是模拟器包，装不上手机）。它不编译 Swift，只读 zip 里的东西，所以能在这台机器上跑。

## 怎么出包（这台 Windows 上编不了 iOS）

iOS App 必须 macOS + Xcode。没 Mac 就走 GitHub Actions 的免费 macOS runner：

1. GitHub 新建仓库，**建议 public**（私有仓库的 macOS runner 要消耗额度，公开仓库免费）。

2. 把本目录推成仓库根目录：
   ```powershell
   cd C:\Users\truhc\Doubao\chats\2026-12-29\new-chat-2\ios-probe
   git remote add origin https://github.com/<你的账号>/ios-test.git
   git push -u origin main
   ```

3. 仓库 Actions → `ios-unsigned-build` → 等跑完（首次约 5–8 分钟）。

4. 下载未签名 IPA，两条路：
   - **Release 直链（推荐，不用登录）**：run 成功后自动发布到 GitHub Release，形如
     `https://github.com/mayBe13/ios-test/releases/download/build-<N>/IOSTest-unsigned.ipa`
   - **永久地址**（永远指向最新那个 build，写进二维码的就是这条）：
     `https://github.com/mayBe13/ios-test/releases/latest/download/IOSTest-unsigned.ipa`
   - 或者 run 页面底部 artifact `IOSTest-unsigned-ipa`（**需要登录**，匿名 API 拿 artifact 是 401）。

改了代码再 push 会自动重出包；想手动重跑用 `workflow_dispatch`。只改文档的提交同样会重出一次包：代码没变、构建号加一，属于正常现象，字节数会跟着变。

## 怎么装机（免费 Apple ID，不花 $99）

一次性准备（本机已完成）：

- Microsoft Store 装 **Apple Devices**（或 iTunes），这是 Windows 跟 iPhone 说话的驱动。✅ 已装
- 装签名工具：**Sideloadly**。✅ 已装在 `%LOCALAPPDATA%\Sideloadly\sideloadly.exe`（用户级，不需要管理员）

> Sideloadly 官方下载的坑：`sideloadly.io/SideloadlySetup64.exe` 约 51,752,556 字节（51 MB）。直连国内网速可能只有 6 KB/s，`Invoke-WebRequest` 很容易只拉到 544 KB 就断，这类残缺包双击会报 `NSIS Error`、winget 也会报哈希不匹配。**先核对文件大小**，不够就是没下完；实在拉不动就换个网络环境下完再拷过来。

步骤：

1. USB 连 iPhone（本机只有 USB-A 口，需要一根 **A 转 C** 线），手机上点「信任」。
2. 打开工具 → 登录 Apple ID（会往你其他设备发验证码）。
3. 把 `IOSTest-unsigned.ipa` 拖进去 → 开始。
4. 手机上：设置 → 通用 → VPN 与设备管理 → 信任开发者证书（**手机这时要联网**）。
5. iOS 16+ 必须开开发者模式：设置 → 隐私与安全性 → 开发者模式 → 打开 → 重启 → 确认。

跑起来之后点右上角「复制」，把那段文本贴回来。

沙盒里的文件也能直接在「文件」App 里看到：`我的 iPhone / iOS Test /`。

---

## 免费账号的三条硬限制

| 项 | 值 |
| --- | --- |
| 描述文件有效期 | **7 天**，到期点开就闪退 |
| 同时安装 App | **3 个**（SideStore 自己占 1 个） |
| App ID 配额 | **10 个 / 滚动 7 天**，卸载不退名额 |

7 天到期不用每次插电脑：装 **SideStore**（fork 自 AltStore，在手机上自行刷新）。2026 年的标准做法是 Windows 侧用 **iloader** 完成首次安装并放配对文件（已装在 `%LOCALAPPDATA%\iloader\iloader.exe`），手机端配 **LocalDevVPN**（App Store 免费）在每次安装/刷新时保持连接。详细步骤见项目目录的 `续签与自刷新方案.md`。

---

## 下一步（等管道通了再谈）

1. 前两条过了 → 说明"自己写 App 装自己手机"这件事成立，可以开始往里塞真正的东西。
2. 第 3 条过 7 天还没测 → 等时间，先别动存储设计。
3. 管道稳定后再决定上层的执行层怎么做（解释器 / 原生移植 / 镜像），那是另一件事，不混在这一步。

> 附：上一版那个 7 探针的版本还在 git 历史里（`git show 32c1da6`），里面的可执行映射和分发成本测量以后要重测可以直接取回来。

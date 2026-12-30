# 插线前的本机体检：把"线到手那晚"会踩的坑提前暴露出来。
#
#   pwsh -File tools\check_host.ps1
#   pwsh -File tools\check_host.ps1 -SkipNet     # 没网时只查本地
#
# 退出码 0 = 线一到就能装；1 = 还有东西没准备好（脚本会指出是哪项）。

param(
    [switch]$SkipNet
)

$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$fail = @()
$warn = @()

function Head($n, $t) { Write-Host "`n[$n] $t" -ForegroundColor Cyan }
function Ok($t)   { Write-Host "  [OK]   $t" -ForegroundColor Green }
function No($t)   { Write-Host "  [FAIL] $t" -ForegroundColor Red; $script:fail += $t }
function Warn($t) { Write-Host "  [WARN] $t" -ForegroundColor Yellow; $script:warn += $t }
function Info($t) { Write-Host "         $t" -ForegroundColor DarkGray }

# ---------- 1. 系统 ----------
Head 1 '系统与 shell'
$os = Get-CimInstance Win32_OperatingSystem
Ok ("Windows " + $os.Caption + " build " + $os.BuildNumber)
$arch64 = [Environment]::Is64BitOperatingSystem
if ($arch64) { Ok '64 位系统（Sideloadly 是 x64，需要这个）' } else { No ('系统不是 64 位（OSArchitecture=' + $os.OSArchitecture + '）') }
Info ("PowerShell " + $PSVersionTable.PSVersion)
if ($PSVersionTable.PSVersion.Major -lt 7) { Warn 'PowerShell 不是 7+，本脚本仍能用，但建议升级' }

# ---------- 2. Apple 驱动 ----------
Head 2 'Apple 设备驱动（Windows 跟 iPhone 说话的前提）'
$pkg = Get-AppxPackage -Name 'AppleInc.AppleDevices' -ErrorAction SilentlyContinue
if ($pkg) {
    Ok ("Apple Devices 已装：版本 " + $pkg.Version)
    $running = Get-Process -Name 'AppleDevices' -ErrorAction SilentlyContinue
    if ($running) { Ok 'AppleDevices 进程在跑（驱动已激活）' }
    else { Warn 'AppleDevices 没在跑 —— 插线前先打开一次「Apple Devices」，否则可能认不到手机' }
} else {
    No 'Apple Devices 没装：Microsoft Store 搜 "Apple Devices" 安装（或装官网 iTunes）'
}
$svc = Get-Service -Name '*apple*' -ErrorAction SilentlyContinue
if ($svc) { Info ('发现服务: ' + (($svc | ForEach-Object { $_.Name }) -join ', ')) }
else { Info '没有 Apple 相关服务 —— 正常，商店版 Apple Devices 不注册服务（这点容易误判）' }
# Sideloadly 官方 FAQ 对 "no devices detected" 的解法是装 web 版 iTunes，所以备一份安装包
$itunesDl = Join-Path (Split-Path -Parent $root) 'downloads\iTunes64Setup.exe'
if (Test-Path -LiteralPath $itunesDl) {
    Info ('备用：web 版 iTunes 安装包已备好 -> ' + $itunesDl)
    Info '      （只在 Sideloadly 报 "no devices detected" / np_client 错误时才装，装了要先卸商店版 Apple Devices）'
} else {
    Info '备用 web 版 iTunes 安装包不在，需要时得现下（约 193 MB）'
}

# ---------- 3. 签名工具 ----------
Head 3 '签名工具'
$sl = Join-Path $env:LOCALAPPDATA 'Sideloadly\sideloadly.exe'
if (Test-Path -LiteralPath $sl) {
    $sz = (Get-Item -LiteralPath $sl).Length
    Ok ("Sideloadly 在：$sl")
    Info ("大小 " + ('{0:N0}' -f $sz) + " 字节")
} else {
    No "Sideloadly 不在：$sl"
}
$il = Join-Path $env:LOCALAPPDATA 'iloader\iloader.exe'
if (Test-Path -LiteralPath $il) {
    Ok ("iloader 在：$il")
} else {
    Warn 'iloader 不在（只有走 SideStore 自刷新路线时才需要）'
}

# ---------- 4. 设备 ----------
Head 4 'iPhone 是否插着'
$dev = @()
try {
    $dev = Get-PnpDevice -PresentOnly -ErrorAction Stop |
           Where-Object { $_.FriendlyName -match 'iPhone|Apple Mobile|Apple USB' }
} catch {
    Info 'Get-PnpDevice 不可用，跳过设备检查'
}
if ($dev -and $dev.Count -gt 0) {
    foreach ($d in $dev) { Ok ("发现设备：" + $d.FriendlyName + " [" + $d.Status + "]") }
    Info '插上了，但第一次连接要在手机上点「信任」并拨锁屏密码'
} else {
    Info '没检测到 iPhone —— 线还没到的话这就是预期结果，不算失败'
}

# ---------- 5. 包 ----------
Head 5 '要装的包'
# IPA 可能放在仓库目录里，也可能放在上一层项目目录里，两个位置都找
$candidates = @(
    (Join-Path $root 'IOSTest-unsigned.ipa'),
    (Join-Path (Split-Path -Parent $root) 'IOSTest-unsigned.ipa')
)
$localIpa = $candidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if ($localIpa) {
    $lsz = (Get-Item -LiteralPath $localIpa).Length
    $lsha = (Get-FileHash -LiteralPath $localIpa -Algorithm SHA256).Hash.ToLower()
    Ok ('本地包存在：' + ('{0:N0}' -f $lsz) + ' 字节')
    Info ('路径 ' + $localIpa)
    Info ('sha256 ' + $lsha)
} else {
    No ('本地没有 IOSTest-unsigned.ipa，找过：' + ($candidates -join ' ; '))
    $lsha = $null
}

if (-not $SkipNet) {
    try {
        $h = @{ 'User-Agent' = 'ios-test-check'; 'Accept' = 'application/vnd.github+json' }
        $rels = Invoke-RestMethod -Uri 'https://api.github.com/repos/mayBe13/ios-test/releases?per_page=20' -Headers $h -TimeoutSec 20
        $newest = $rels | Where-Object { $_.tag_name -match '^build-(\d+)$' } |
                  Sort-Object { [int]($_.tag_name -replace 'build-', '') } -Descending |
                  Select-Object -First 1
        if ($newest) {
            $a = $newest.assets | Where-Object { $_.name -eq 'IOSTest-unsigned.ipa' }
            $s = $newest.assets | Where-Object { $_.name -eq 'IOSTest-unsigned.ipa.sha256' }
            Ok ("最新 Release：" + $newest.tag_name + "，" + ('{0:N0}' -f $a.size) + " 字节")
            if ($s) {
                $rs = (Invoke-RestMethod -Uri $s.browser_download_url -Headers @{ 'User-Agent' = 'ios-test-check' } -TimeoutSec 20).Trim()
                $rsha = ($rs -split '\s+')[0]
                Info ("远端 sha256 " + $rsha)
                if ($lsha) {
                    if ($lsha -eq $rsha.ToLower()) { Ok '本地包就是最新那份（哈希一致）' }
                    else { Warn '本地包与最新 Release 不同，建议重新下载（或确认你不是故意用旧版）' }
                }
            } else {
                Warn '这个 Release 没有 .sha256 附件（老版本才有这种情况）'
            }
        } else {
            Warn '没在 Release 列表里找到形如 build-N 的标签'
        }
    } catch {
        Warn ("查 Release 失败：" + $_.Exception.Message)
        Info '网络问题不影响插线装机，只是没法核对是否最新'
    }
}

# ---------- 6. 结论 ----------
Head 6 '结论'
if ($fail.Count -eq 0) {
    Write-Host '  本机准备完毕。线一到：' -ForegroundColor Green
    Write-Host '    1) 打开一次 Apple Devices，插线，手机上点「信任」并输锁屏密码' -ForegroundColor Green
    Write-Host '    2) 手机开「开发者模式」（设置 → 隐私与安全性 → 开发者模式 → 重启确认）' -ForegroundColor Green
    Write-Host '    3) Sideloadly 拖入 IOSTest-unsigned.ipa，登录免费 Apple ID，开始签名' -ForegroundColor Green
    Write-Host '    4) 打开 App 点「复制」，把那段文本存成 first.txt，跑 tools\check_result.py first.txt' -ForegroundColor Green
} else {
    Write-Host ("  还有 " + $fail.Count + " 项没准备好：") -ForegroundColor Red
    $fail | ForEach-Object { Write-Host ("    - " + $_) -ForegroundColor Red }
}
if ($warn.Count -gt 0) {
    Write-Host ("`n  提醒 " + $warn.Count + " 条（不阻塞装机）：") -ForegroundColor Yellow
    $warn | ForEach-Object { Write-Host ("    - " + $_) -ForegroundColor Yellow }
}

if ($fail.Count -gt 0) { exit 1 }
exit 0

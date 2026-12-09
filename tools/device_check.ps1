#Requires -Version 5.1
<#
  Android real-device check helper.

  Usage:
    powershell -ExecutionPolicy Bypass -File tools\device_check.ps1
    powershell -ExecutionPolicy Bypass -File tools\device_check.ps1 -SkipInstall

  For every connected device it will:
    1. print model / Android version / ABI
    2. install the APK (unless -SkipInstall)
    3. launch the app
    4. grab a screenshot and 400 lines of logcat
  Output goes to out\device-test\<serial>\ .
#>
param(
    [switch]$SkipInstall,
    [int]$WaitSeconds = 10
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $root

function Find-Adb {
    $cands = @()
    if ($env:ANDROID_SDK_ROOT) { $cands += (Join-Path $env:ANDROID_SDK_ROOT 'platform-tools\adb.exe') }
    if ($env:ANDROID_HOME)     { $cands += (Join-Path $env:ANDROID_HOME 'platform-tools\adb.exe') }
    $cands += 'D:\Android\Sdk\platform-tools\adb.exe'
    $cands += 'C:\Android\Sdk\platform-tools\adb.exe'
    foreach ($c in $cands) { if ($c -and (Test-Path $c)) { return $c } }
    $cmd = Get-Command adb -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    throw 'adb not found. Set ANDROID_SDK_ROOT or install platform-tools.'
}

$adb = Find-Adb
Write-Output "adb: $adb"

$apk = Get-ChildItem (Join-Path $root 'out\apk') -Filter *.apk -ErrorAction SilentlyContinue |
       Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $apk) { throw 'No APK found under out\apk.' }
Write-Output ("apk: {0} ({1:N1} MB, built {2})" -f $apk.Name, ($apk.Length / 1MB), $apk.LastWriteTime)

# --- devices ---------------------------------------------------------------
$lines = & $adb devices | Select-Object -Skip 1 | Where-Object { $_.Trim() -ne '' }
$devices = @()
foreach ($l in $lines) {
    $parts = $l -split "`t"
    if ($parts.Count -ge 2 -and $parts[1].Trim() -eq 'device') { $devices += $parts[0].Trim() }
    elseif ($parts.Count -ge 2) { Write-Output ("skip {0}: state={1}" -f $parts[0].Trim(), $parts[1].Trim()) }
}

if ($devices.Count -eq 0) {
    Write-Output ''
    Write-Output 'No authorized device attached.'
    Write-Output 'Connect the phone by USB, unlock it, choose "File transfer / MTP" and accept the USB debugging prompt.'
    Write-Output 'Huawei: Settings > System > Developer options > USB debugging (also enable "Allow ADB debugging in charge only mode").'
    Write-Output 'Xiaomi: Settings > About phone > tap MIUI version 7x > Developer options > USB debugging, and turn on "USB debugging (Security settings)".'
    exit 2
}

$outRoot = Join-Path $root 'out\device-test'
New-Item -ItemType Directory -Force -Path $outRoot | Out-Null

$summary = @()
foreach ($serial in $devices) {
    Write-Output ''
    Write-Output "==== $serial ===="
    $dir = Join-Path $outRoot $serial
    New-Item -ItemType Directory -Force -Path $dir | Out-Null

    $get = { param($p) (& $adb -s $serial shell getprop $p) -join '' }
    $model  = & $get 'ro.product.model'
    $brand  = & $get 'ro.product.brand'
    $rel    = & $get 'ro.build.version.release'
    $sdk    = & $get 'ro.build.version.sdk'
    $abi    = & $get 'ro.product.cpu.abi'
    Write-Output ("model={0} brand={1} android={2} (sdk {3}) abi={4}" -f $model.Trim(), $brand.Trim(), $rel.Trim(), $sdk.Trim(), $abi.Trim())

    if (-not $SkipInstall) {
        Write-Output 'installing ...'
        $inst = & $adb -s $serial install -r -d $apk.FullName 2>&1
        $inst | ForEach-Object { Write-Output "  $_" }
        $ok = ($inst -join ' ') -match 'Success'
        if (-not $ok) {
            Write-Output '  INSTALL FAILED - see message above (common: signature mismatch -> uninstall first; storage full; MIUI needs "install via USB" enabled)'
            $summary += ("{0}  {1} {2}  install=FAILED" -f $serial, $brand.Trim(), $model.Trim())
            continue
        }
    }

    Write-Output 'launching ...'
    & $adb -s $serial shell monkey -p cn.shanghai.xiangshan.assetcollect -c android.intent.category.LAUNCHER 1 2>&1 | Out-Null
    Start-Sleep -Seconds $WaitSeconds

    $top = (& $adb -s $serial shell dumpsys activity activities 2>$null | Select-String -Pattern 'topResumedActivity|mResumedActivity' | Select-Object -First 1)
    Write-Output ("foreground: {0}" -f ($top -replace '\s+', ' ').Trim())

    & $adb -s $serial shell screencap -p /sdcard/wb_shot.png | Out-Null
    & $adb -s $serial pull /sdcard/wb_shot.png (Join-Path $dir 'startup.png') 2>&1 | Out-Null
    & $adb -s $serial shell rm -f /sdcard/wb_shot.png | Out-Null
    Write-Output ("screenshot -> {0}" -f (Join-Path $dir 'startup.png'))

    & $adb -s $serial logcat -d -t 400 | Out-File -FilePath (Join-Path $dir 'logcat.txt') -Encoding utf8
    $bad = & $adb -s $serial logcat -d -t 800 | Select-String -Pattern 'FATAL EXCEPTION|AndroidRuntime.*E |UniApp.*Error'
    if ($bad) { Write-Output 'logcat contains errors:'; $bad | ForEach-Object { Write-Output "  $_" } }

    $summary += ("{0}  {1} {2}  android {3}  install=OK" -f $serial, $brand.Trim(), $model.Trim(), $rel.Trim())
}

Write-Output ''
Write-Output '==== summary ===='
$summary | ForEach-Object { Write-Output $_ }
Write-Output ''
Write-Output ("evidence dir: {0}" -f $outRoot)
Write-Output 'Next, on each phone tap through: import xlsx / scan / photo / export ZIP / records scroll / 1616-row list.'

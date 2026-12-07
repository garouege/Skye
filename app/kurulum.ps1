# Skye kurulum yardımcısı: neyin kurulu olduğuna bakar, eksikleri kullanıcıya sorarak kurar.
# Python yokken de çalışsın diye PowerShell + Windows Forms ile yazıldı (her Windows'ta hazır).
# Kurulumlar winget ile, kullanıcı hesabına (yönetici izni istemeden) yapılır.
param([switch]$Test)

$ErrorActionPreference = "Continue"
$App = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = Split-Path -Parent $App
$Log = Join-Path $env:TEMP "skye_kurulum.log"
$PyId = "Python.Python.3.13"
$Models = @(
    @{ Id = "qwen3-vl:8b-instruct"; Text = "qwen3-vl:8b-instruct  (önerilen, ~6 GB, ekranı görebilir)" },
    @{ Id = "gemma3:4b";            Text = "gemma3:4b  (daha küçük, ~3 GB, zayıf bilgisayarlar için)" }
)

function Update-PathEnv {
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
}

function Find-Python {
    # önce py başlatıcısı; sonra python.exe (Microsoft Store'un sahte kısayolu sayılmaz)
    try { $p = & py -3 -c "import sys; print(sys.executable)" 2>$null; if ($LASTEXITCODE -eq 0 -and $p) { return ($p | Select-Object -Last 1).Trim() } } catch {}
    foreach ($c in @(Get-Command python -All -ErrorAction SilentlyContinue)) {
        if ($c.Source -like "*WindowsApps*") { continue }
        try { $p = & $c.Source -c "import sys; print(sys.executable)" 2>$null; if ($LASTEXITCODE -eq 0 -and $p) { return ($p | Select-Object -Last 1).Trim() } } catch {}
    }
    return $null
}

function Test-Packages($py) {
    if (-not $py) { return $false }
    & $py -c "import PIL, webview, comtypes" 2>$null | Out-Null
    return ($LASTEXITCODE -eq 0)
}

function Find-Ollama {
    $c = Get-Command ollama -ErrorAction SilentlyContinue
    if ($c) { return $c.Source }
    $p = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
    if (Test-Path $p) { return $p }
    return $null
}

function Get-OllamaModels($ol) {
    if (-not $ol) { return @() }
    $out = & $ol list 2>$null
    if ($LASTEXITCODE -ne 0) { return $null }          # sunucu kapalı
    return @($out | Select-Object -Skip 1 | ForEach-Object { ($_ -split "\s+")[0] })
}

function Start-OllamaServer($ol) {
    if ($null -eq (Get-OllamaModels $ol)) {
        Start-Process -FilePath $ol -ArgumentList "serve" -WindowStyle Hidden | Out-Null
        Start-Sleep -Seconds 4
    }
}

function Get-State {
    Update-PathEnv
    $py = Find-Python
    $ol = Find-Ollama
    $models = if ($ol) { Get-OllamaModels $ol } else { @() }
    if ($null -eq $models -and $ol) { Start-OllamaServer $ol; $models = Get-OllamaModels $ol }
    [pscustomobject]@{
        Python   = $py
        Packages = (Test-Packages $py)
        Ollama   = $ol
        Models   = @($models)
        Winget   = [bool](Get-Command winget -ErrorAction SilentlyContinue)
    }
}

if ($Test) { Get-State | Format-List; return }

# ------------------------------------------------------------------ pencere
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()

$font = New-Object System.Drawing.Font("Segoe UI", 10)
$form = New-Object System.Windows.Forms.Form
$form.Text = "Skye Kurulum"
$form.Size = New-Object System.Drawing.Size(620, 600)
$form.StartPosition = "CenterScreen"
$form.FormBorderStyle = "FixedDialog"
$form.MaximizeBox = $false
$form.Font = $font
$ico = Join-Path $App "ui\skye.ico"
if (Test-Path $ico) { $form.Icon = New-Object System.Drawing.Icon($ico) }

function New-Label($text, $x, $y, $w, $h, $bold = $false) {
    $l = New-Object System.Windows.Forms.Label
    $l.Text = $text; $l.Location = New-Object System.Drawing.Point($x, $y); $l.Size = New-Object System.Drawing.Size($w, $h)
    if ($bold) { $l.Font = New-Object System.Drawing.Font("Segoe UI", 13, [System.Drawing.FontStyle]::Bold) }
    $form.Controls.Add($l); return $l
}
function New-Check($text, $y) {
    $c = New-Object System.Windows.Forms.CheckBox
    $c.Text = $text; $c.Location = New-Object System.Drawing.Point(24, $y); $c.Size = New-Object System.Drawing.Size(330, 26)
    $form.Controls.Add($c); return $c
}

New-Label "Skye kurulum yardımcısı" 20 14 560 30 $true | Out-Null
New-Label "Skye'ın çalışması için gerekenler aşağıda. Kurulu olmayanları seç, 'Kur'a bas. Her şey senin Windows hesabına kurulur; yönetici şifresi gerekmez." 22 48 560 44 | Out-Null

$cPy  = New-Check "Python 3.13  (~30 MB)" 100
$sPy  = New-Label "" 360 104 230 24
$cPkg = New-Check "Python paketleri (Pillow, pywebview, comtypes)" 132
$sPkg = New-Label "" 360 136 230 24
$cOl  = New-Check "Ollama: yerel yapay zekâ  (~1 GB)" 164
$sOl  = New-Label "" 360 168 230 24
$cMod = New-Check "Dil modeli:" 196
$sMod = New-Label "" 360 200 230 24
$mod = New-Object System.Windows.Forms.ComboBox
$mod.DropDownStyle = "DropDownList"; $mod.Location = New-Object System.Drawing.Point(44, 226); $mod.Size = New-Object System.Drawing.Size(420, 26)
$Models | ForEach-Object { [void]$mod.Items.Add($_.Text) }; $mod.SelectedIndex = 0
$form.Controls.Add($mod)
$cLnk = New-Check "Masaüstüne Skye kısayolu koy" 262
$cRun = New-Check "Kurulum bitince Skye'ı başlat" 290
$cLnk.Checked = $true; $cRun.Checked = $true

$bar = New-Object System.Windows.Forms.ProgressBar
$bar.Location = New-Object System.Drawing.Point(24, 326); $bar.Size = New-Object System.Drawing.Size(556, 16); $bar.Style = "Blocks"
$form.Controls.Add($bar)
$now = New-Label "" 24 346 556 22
$box = New-Object System.Windows.Forms.TextBox
$box.Multiline = $true; $box.ReadOnly = $true; $box.ScrollBars = "Vertical"
$box.Location = New-Object System.Drawing.Point(24, 372); $box.Size = New-Object System.Drawing.Size(556, 120)
$box.Font = New-Object System.Drawing.Font("Consolas", 9)
$form.Controls.Add($box)

$go = New-Object System.Windows.Forms.Button
$go.Text = "Kur"; $go.Location = New-Object System.Drawing.Point(384, 506); $go.Size = New-Object System.Drawing.Size(96, 34)
$form.Controls.Add($go); $form.AcceptButton = $go
$close = New-Object System.Windows.Forms.Button
$close.Text = "Kapat"; $close.Location = New-Object System.Drawing.Point(486, 506); $close.Size = New-Object System.Drawing.Size(96, 34)
$close.Add_Click({ $form.Close() })
$form.Controls.Add($close)

function Write-Box($t) { $box.AppendText($t + [Environment]::NewLine) }

function Set-Row($check, $label, $ok, $okText, $noText) {
    $label.Text = if ($ok) { "✓ $okText" } else { $noText }
    $label.ForeColor = if ($ok) { [System.Drawing.Color]::SeaGreen } else { [System.Drawing.Color]::DarkOrange }
    $check.Checked = -not $ok
}

function Show-State {
    $now.Text = "Bilgisayar kontrol ediliyor…"; $form.Refresh()
    $script:State = Get-State
    $s = $script:State
    Set-Row $cPy $sPy ([bool]$s.Python) "kurulu" "kurulu değil"
    Set-Row $cPkg $sPkg $s.Packages "kurulu" "eksik"
    Set-Row $cOl $sOl ([bool]$s.Ollama) "kurulu" "kurulu değil"
    $have = @($Models | Where-Object { $s.Models -contains $_.Id } | ForEach-Object { $_.Id })
    Set-Row $cMod $sMod ($have.Count -gt 0) ("var: " + ($have -join ", ")) "indirilmemiş"
    $now.Text = if ($s.Winget) { "Hazır." } else { "Uyarı: winget bulunamadı. Microsoft Store'dan 'Uygulama Yükleyicisi'ni kur ya da eksikleri elle kur." }
}

# --------------------------------------------------------- adım adım kurulum
# Her adım ayrı bir süreçte, gizli pencerede çalışır; çıktısı günlüğe yazılır, pencere donmaz.
$script:Queue = New-Object System.Collections.Queue
$script:Proc = $null
$script:Step = $null
$script:Total = 0
$script:Failed = @()
$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 500

function Add-Step($name, [scriptblock]$cmd) { $script:Queue.Enqueue(@{ Name = $name; Cmd = $cmd }) }

function Start-Next {
    if ($script:Queue.Count -eq 0) { Complete-Setup; return }
    $script:Step = $script:Queue.Dequeue()
    Update-PathEnv
    $line = & $script:Step.Cmd
    if (-not $line) { Write-Box "✗ $($script:Step.Name): gereken program bulunamadı"; $script:Failed += $script:Step.Name; Start-Next; return }
    Write-Box "→ $($script:Step.Name)"
    $now.Text = $script:Step.Name + "…"
    Set-Content -Path $Log -Value "" -Encoding UTF8
    $script:Proc = Start-Process -FilePath "cmd.exe" -ArgumentList "/c `"$line > `"$Log`" 2>&1`"" -WindowStyle Hidden -PassThru
}

function Complete-Setup {
    $timer.Stop()
    $bar.Value = $bar.Maximum
    if ($cLnk.Checked) {
        try {
            $sh = New-Object -ComObject WScript.Shell
            $lnk = $sh.CreateShortcut((Join-Path ([Environment]::GetFolderPath("Desktop")) "Skye.lnk"))
            $lnk.TargetPath = Join-Path $Root "Start Skye.bat"
            $lnk.WorkingDirectory = $Root
            if (Test-Path $ico) { $lnk.IconLocation = $ico }
            $lnk.WindowStyle = 7
            $lnk.Save()
            Write-Box "✓ Masaüstüne kısayol kondu"
        } catch { Write-Box "✗ Kısayol konamadı: $($_.Exception.Message)" }
    }
    Show-State
    if ($script:Failed.Count) {
        $now.Text = "Bitti, ama şunlar olmadı: " + ($script:Failed -join ", ") + ". Ayrıntı: $Log"
    } else {
        $now.Text = "Kurulum tamam!"
        if ($cRun.Checked) { Start-Process -FilePath (Join-Path $Root "Start Skye.bat") -WorkingDirectory $Root -WindowStyle Hidden }
    }
    $go.Enabled = $true; $close.Enabled = $true
}

$timer.Add_Tick({
    if (-not $script:Proc) { return }
    try {
        $t = Get-Content -Path $Log -Raw -ErrorAction SilentlyContinue
        if ($t) {
            $last = ($t -split "[`r`n]+" | Where-Object { $_.Trim() } | Select-Object -Last 1)
            if ($last) { $now.Text = $script:Step.Name + ": " + $last.Trim().Substring(0, [Math]::Min(80, $last.Trim().Length)) }
        }
    } catch {}
    if ($script:Proc.HasExited) {
        $code = $script:Proc.ExitCode
        $script:Proc = $null
        # winget: "zaten kurulu" (-1978335189) da başarı sayılır
        if ($code -eq 0 -or $code -eq -1978335189) { Write-Box "  ✓ tamam" }
        else { Write-Box "  ✗ olmadı (kod $code)"; $script:Failed += $script:Step.Name }
        $bar.Value = [Math]::Min($bar.Maximum, $bar.Value + 1)
        Start-Next
    }
})

$go.Add_Click({
    $script:Queue.Clear(); $script:Failed = @()
    # adımların komutları sırası gelince hesaplanır (Python/Ollama önceki adımda yeni kurulmuş olabilir)
    $script:Wg = "winget install -e --accept-package-agreements --accept-source-agreements --silent --disable-interactivity"
    $script:ModelId = $Models[$mod.SelectedIndex].Id
    if ($cPy.Checked)  { Add-Step "Python 3.13 kuruluyor" { "$script:Wg --scope user --id $PyId" } }
    if ($cPkg.Checked) { Add-Step "Python paketleri kuruluyor" { $py = Find-Python; if ($py) { "`"$py`" -m pip install --upgrade -r `"$Root\requirements.txt`"" } } }
    if ($cOl.Checked)  { Add-Step "Ollama kuruluyor" { "$script:Wg --id Ollama.Ollama" } }
    if ($cMod.Checked) {
        Add-Step "Dil modeli indiriliyor ($script:ModelId)" { $ol = Find-Ollama; if ($ol) { Start-OllamaServer $ol; "`"$ol`" pull $script:ModelId" } }
    }
    $script:Total = $script:Queue.Count
    $bar.Maximum = [Math]::Max(1, $script:Total); $bar.Value = 0
    $box.Clear()
    if ($script:Total -eq 0) { Write-Box "Kurulacak bir şey seçilmedi."; Complete-Setup; return }
    $go.Enabled = $false; $close.Enabled = $false
    $timer.Start()
    Start-Next
})

$form.Add_Shown({ Show-State })
$form.Add_FormClosing({ if ($script:Proc -and -not $script:Proc.HasExited) { $_.Cancel = $true; [System.Windows.Forms.MessageBox]::Show("Kurulum sürüyor, bitmesini bekle.", "Skye Kurulum") | Out-Null } })
[void]$form.ShowDialog()

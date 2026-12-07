param([int]$Seconds = 60, [string]$Out = "idle.json")
# Skye'ın (python + webview alt süreçleri) ve Ollama'nın boştaki kaynak kullanımı.
$all = Get-CimInstance Win32_Process
$root = $all | Where-Object { $_.CommandLine -like '*skye.py*' }
$ids = New-Object System.Collections.Generic.HashSet[int]
foreach ($r in $root) { [void]$ids.Add([int]$r.ProcessId) }
do {
    $n = $ids.Count
    foreach ($p in $all) { if ($ids.Contains([int]$p.ParentProcessId)) { [void]$ids.Add([int]$p.ProcessId) } }
} while ($ids.Count -ne $n)
$oll = @($all | Where-Object { $_.Name -like 'ollama*' } | ForEach-Object { [int]$_.ProcessId })

function Get-Cpu($pids) { $t = 0.0; foreach ($i in $pids) { try { $t += (Get-Process -Id $i -ErrorAction Stop).TotalProcessorTime.TotalSeconds } catch {} }; $t }
function Get-Mem($pids) { $t = 0; foreach ($i in $pids) { try { $t += (Get-Process -Id $i -ErrorAction Stop).WorkingSet64 } catch {} }; $t }

$skyeIds = @($ids)
$c0s = Get-Cpu $skyeIds; $c0o = Get-Cpu $oll; $t0 = Get-Date
$gpu = @(); $vram = @(); $gpuSkye = @(); $gpuOll = @()
$end = (Get-Date).AddSeconds($Seconds)
while ((Get-Date) -lt $end) {
    $s = (Get-Counter '\GPU Engine(*)\Utilization Percentage', '\GPU Adapter Memory(*)\Dedicated Usage' -ErrorAction SilentlyContinue).CounterSamples
    $eng = $s | Where-Object { $_.Path -like '*gpu engine*' }
    $gpu += ($eng | Where-Object { $_.InstanceName -like '*engtype_3d*' -or $_.InstanceName -like '*engtype_compute*' } | Measure-Object CookedValue -Sum).Sum
    $gpuSkye += ($eng | Where-Object { $iname = $_.InstanceName; $skyeIds | Where-Object { $iname -like "pid_$($_)_*" } } | Measure-Object CookedValue -Sum).Sum
    $gpuOll += ($eng | Where-Object { $iname = $_.InstanceName; $oll | Where-Object { $iname -like "pid_$($_)_*" } } | Measure-Object CookedValue -Sum).Sum
    $vram += (($s | Where-Object { $_.Path -like '*adapter memory*' } | Measure-Object CookedValue -Maximum).Maximum / 1MB)
}
$el = ((Get-Date) - $t0).TotalSeconds
$cores = (Get-CimInstance Win32_ComputerSystem).NumberOfLogicalProcessors
$r = [ordered]@{
    seconds = [math]::Round($el, 1)
    skye_processes = $skyeIds.Count
    skye_cpu_pct = [math]::Round(((Get-Cpu $skyeIds) - $c0s) / $el / $cores * 100, 2)
    skye_ram_mb = [math]::Round((Get-Mem $skyeIds) / 1MB, 0)
    ollama_cpu_pct = [math]::Round(((Get-Cpu $oll) - $c0o) / $el / $cores * 100, 2)
    ollama_ram_mb = [math]::Round((Get-Mem $oll) / 1MB, 0)
    gpu_total_avg_pct = [math]::Round(($gpu | Measure-Object -Average).Average, 1)
    gpu_skye_avg_pct = [math]::Round(($gpuSkye | Measure-Object -Average).Average, 2)
    gpu_ollama_avg_pct = [math]::Round(($gpuOll | Measure-Object -Average).Average, 2)
    gpu_ollama_max_pct = [math]::Round(($gpuOll | Measure-Object -Maximum).Maximum, 1)
    vram_used_mb = [math]::Round(($vram | Measure-Object -Average).Average, 0)
    samples = $gpu.Count
}
$r | ConvertTo-Json | Out-File -Encoding utf8 $Out
$r | ConvertTo-Json

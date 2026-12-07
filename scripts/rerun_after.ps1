# รอให้การเทรนชุดหลัก (PID ที่ส่งมา) จบ แล้วทดสอบ YOLO+Qwen ของ YOLOv8l/YOLOv9c ใหม่ด้วยกฎล่าสุด
param([int]$WaitPid)
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
while (Get-Process -Id $WaitPid -ErrorAction SilentlyContinue) { Start-Sleep 60 }
foreach ($m in 'YOLOv8l', 'YOLOv9c') {
    $s = Join-Path $root "results\$m\summary.json"
    if (Test-Path $s) { Rename-Item $s "summary_oldrule.json" -Force }
}
python -u scripts/run_experiments.py *> data\rerun_log.txt

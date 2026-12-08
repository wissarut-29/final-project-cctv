<#
ซิงก์งานระหว่างเครื่องนี้ กับเซิร์ฟเวอร์ของทีม (ผ่าน Tailscale)

  โค้ด/เอกสาร  -> ผ่าน GitHub (git push / git pull)
  ไฟล์ใหญ่     -> ส่งตรงผ่าน ssh (dataset, runs, results, weights ที่ .gitignore ไม่เก็บ)

วิธีใช้ (รันจากโฟลเดอร์โปรเจ็ค):
  .\scripts\sync_server.ps1 status    ดูว่าเครื่องนี้กับเซิร์ฟเวอร์ตรงกันไหม
  .\scripts\sync_server.ps1 push      ส่งโค้ดในเครื่องนี้ (ที่ commit แล้ว) ขึ้น GitHub แล้วให้เซิร์ฟเวอร์ pull
  .\scripts\sync_server.ps1 pull      ให้เซิร์ฟเวอร์ push งานที่ commit ไว้ แล้วเครื่องนี้ pull ลงมา
  .\scripts\sync_server.ps1 results   ดึงผลเทรน runs/ และ results/ จากเซิร์ฟเวอร์ลงเครื่องนี้
  .\scripts\sync_server.ps1 dataset   ส่ง data/dataset (images + labels) ขึ้นเซิร์ฟเวอร์

push/pull ใช้ branch ที่ checkout อยู่ในเครื่องนี้ เซิร์ฟเวอร์ต้องอยู่ branch เดียวกัน (ไม่ตรงจะหยุดก่อน)

ไม่ลบไฟล์ฝั่งใดทิ้ง: results/dataset แค่เพิ่มหรือเขียนทับไฟล์ชื่อเดียวกัน
#>
param([Parameter(Mandatory)][ValidateSet("status", "push", "pull", "results", "dataset")][string]$cmd)

$ErrorActionPreference = "Stop"
$Server = $env:CCTV_SERVER   # เช่น user@ip ของเซิร์ฟเวอร์ (ไม่เก็บใน repo)
if (-not $Server) { throw "ตั้งค่า `$env:CCTV_SERVER ก่อน เช่น `$env:CCTV_SERVER = `"user@ip`"" }
$Remote = "~/cctv/ai-home-intruder-detection"
$Root = Split-Path $PSScriptRoot -Parent
Set-Location $Root

function Invoke-Remote([string]$c) {
    ssh -o BatchMode=yes $Server "cd $Remote && $c"
    if ($LASTEXITCODE -ne 0) { throw "คำสั่งบนเซิร์ฟเวอร์ล้มเหลว: $c" }
}

# PowerShell 5.1 ส่งข้อมูลไบนารีผ่าน pipe ไม่ได้ เลยให้ cmd ต่อ ssh กับ tar เอง
function Invoke-Cmd([string]$c) {
    cmd /c $c
    if ($LASTEXITCODE -ne 0) { throw "ล้มเหลว: $c" }
}

# branch ที่ checkout อยู่ในเครื่องนี้ และต้องตรงกับ branch บนเซิร์ฟเวอร์
function Get-SyncBranch {
    $b = (git rev-parse --abbrev-ref HEAD).Trim()
    if ($LASTEXITCODE -ne 0 -or $b -eq "HEAD") { throw "เครื่องนี้ไม่ได้อยู่บน branch ใด (detached HEAD)" }
    $r = (ssh -o BatchMode=yes $Server "cd $Remote && git rev-parse --abbrev-ref HEAD" | Out-String).Trim()
    if ($LASTEXITCODE -ne 0) { throw "อ่าน branch บนเซิร์ฟเวอร์ไม่ได้" }
    if ($r -ne $b) { throw "branch ไม่ตรงกัน: เครื่องนี้ '$b' แต่เซิร์ฟเวอร์ '$r' ให้ checkout ให้ตรงกันก่อน" }
    return $b
}

switch ($cmd) {
    "status" {
        git fetch -q origin
        Write-Host "== เครื่องนี้" -ForegroundColor Cyan
        git status -sb | Select-Object -First 15
        git log --oneline -1
        Write-Host "== เซิร์ฟเวอร์" -ForegroundColor Cyan
        Invoke-Remote "git fetch -q origin 2>/dev/null; git status -sb | head -15; git log --oneline -1"
    }
    "push" {
        if (git status --porcelain) { Write-Warning "มีไฟล์ที่ยังไม่ได้ commit ในเครื่องนี้ (จะส่งเฉพาะที่ commit แล้ว)" }
        $Branch = Get-SyncBranch
        git push origin $Branch
        if ($LASTEXITCODE -ne 0) { throw "git push ล้มเหลว" }
        Invoke-Remote "git pull --ff-only origin $Branch && git log --oneline -1"
    }
    "pull" {
        $Branch = Get-SyncBranch
        Invoke-Remote "git status --porcelain | grep -q . && echo 'เตือน: บนเซิร์ฟเวอร์มีไฟล์ที่ยังไม่ได้ commit'; git push origin $Branch"
        git pull --ff-only origin $Branch
        if ($LASTEXITCODE -ne 0) { throw "git pull ล้มเหลว" }
        git log --oneline -1
    }
    "results" {
        Invoke-Cmd "ssh -o BatchMode=yes $Server `"cd $Remote && tar -cf - runs results`" | tar -xf - -C `"$Root`""
        Write-Host "ดึง runs/ และ results/ จากเซิร์ฟเวอร์แล้ว" -ForegroundColor Green
    }
    "dataset" {
        Invoke-Cmd "tar -cf - -C `"$Root`" data/dataset/images data/dataset/labels data/dataset/stats.csv | ssh -o BatchMode=yes $Server `"cd $Remote && tar -xf -`""
        Write-Host "ส่ง data/dataset ขึ้นเซิร์ฟเวอร์แล้ว (data.yaml ฝั่งเซิร์ฟเวอร์ไม่ถูกแตะ)" -ForegroundColor Green
    }
}

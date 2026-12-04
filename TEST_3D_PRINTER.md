# Test: can Gestion Labo reach our FlashForge Dreamer?

**Goal:** check that a PC running Gestion Labo can connect to the school's **FlashForge Dreamer** (label `IMP.3D04`) over Wi-Fi and read information from it.

**What this test is:** a read-only connection check, done with a small script, then from inside the application's server container.

**What it is not:** Gestion Labo has **no printer feature yet**. Nothing appears in the application's screens, and nothing in its code or database is changed. If the test works, the feature can be built afterwards.

**Time:** about 20 minutes at home to prepare, 30 minutes next to the printer.

## 0. Safety rules (read first)

1. Get the lab supervisor's **permission**.
2. Test only when the printer is **idle** and nobody else is using it.
3. **Never change the printer's network configuration.** Do not open the `10.10.100.254` web page to change "Work Mode" or "STA Setting". The manual warns that a wrong setting can stop the printer from ever connecting by Wi-Fi again.
4. No factory reset, no firmware update.
5. Run only the commands in this guide. **Never send other commands**: they can heat or move the printer.
6. The nozzle and platform can be hot. Keep hands out.

## 1. What you need

- A **Windows PC with Wi-Fi** (a laptop). A desktop without Wi-Fi cannot join the printer's hotspot.
- Gestion Labo installed on that PC from https://github.com/Mouss2000/I.E (branch `main`), following `INSTALLATION.md`. It is only needed for step 6.
- Optional: **FlashPrint** (FlashForge's free software), to double-check the connection.

## 2. Prepare at home (with internet)

The printer's hotspot has no internet, so download and build everything first.

1. Update the project and start the application (adjust the path if you cloned it elsewhere):

```powershell
cd "$([Environment]::GetFolderPath('Desktop'))\I.E"
git pull
docker compose up -d --build
docker compose ps
```

2. `backend` must show **Up (healthy)**, and http://localhost:28080 must open.
3. Test that the app also runs **without internet**: turn Wi-Fi off, run `docker compose stop`, then `docker compose up -d`, and open http://localhost:28080 again. Turn Wi-Fi back on.
4. Create a folder `Desktop\printer-test`, open **Notepad**, paste the script below, and save it in that folder as `test-printer.ps1` (in "Save as type", choose **All files**).

```powershell
# test-printer.ps1 - read-only check of a FlashForge Dreamer over Wi-Fi.
# It asks the printer who it is and how it is. It never heats, moves, prints or changes settings.
param(
    [string]$Ip = '10.10.100.254',
    [int]$Port = 8899
)
$ErrorActionPreference = 'Stop'
$report = New-Object System.Collections.Generic.List[string]
$resultFile = Join-Path $PSScriptRoot 'printer-test-result.txt'

function Write-Report([string]$Text) { Write-Host $Text; $report.Add($Text) }
function Save-Report { $report | Set-Content -Path $resultFile -Encoding utf8; Write-Host "`nSaved: $resultFile" }

Write-Report "Printer test ${Ip}:$Port - $(Get-Date -Format 'yyyy-MM-dd HH:mm')"

$client = New-Object System.Net.Sockets.TcpClient
try {
    $pending = $client.BeginConnect($Ip, $Port, $null, $null)
    if (-not $pending.AsyncWaitHandle.WaitOne(5000)) { throw 'no answer within 5 seconds' }
    $client.EndConnect($pending)
} catch {
    Write-Report "RESULT: FAILED - cannot connect ($($_.Exception.Message))"
    $client.Close(); Save-Report; exit 1
}
Write-Report 'Connected.'
$stream = $client.GetStream()

function Send-PrinterQuery([string]$Command) {
    $bytes = [Text.Encoding]::ASCII.GetBytes("~$Command`r`n")
    $stream.Write($bytes, 0, $bytes.Length)
    $buffer = New-Object byte[] 4096
    $reply = ''
    $limit = (Get-Date).AddSeconds(4)
    while ((Get-Date) -lt $limit) {
        if ($stream.DataAvailable) {
            $count = $stream.Read($buffer, 0, $buffer.Length)
            $reply += [Text.Encoding]::ASCII.GetString($buffer, 0, $count)
            if ($reply -match '(?m)^ok\s*$') { break }
        } else {
            Start-Sleep -Milliseconds 100
        }
    }
    return $reply.Trim()
}

# Fixed list on purpose: M601 asks for the connection, M115/M119/M105/M27 only read, M602 releases.
$replies = @{}
try {
    foreach ($command in 'M601 S1', 'M115', 'M119', 'M105', 'M27') {
        $reply = Send-PrinterQuery $command
        $replies[$command] = $reply
        Write-Report "`n>>> ~$command"
        if ($reply) { Write-Report $reply } else { Write-Report '(no reply)' }
    }
} catch {
    Write-Report "Communication error: $($_.Exception.Message)"
} finally {
    try {
        Write-Report "`n>>> ~M602 (release)"
        Write-Report (Send-PrinterQuery 'M602')
    } catch { Write-Report 'Release not confirmed.' }
    $client.Close()
}

if ($replies['M115'] -match 'Machine|Firmware') {
    Write-Report "`nRESULT: OK - the printer answered and identified itself."
} elseif (($replies.Values | Where-Object { $_ }).Count -gt 0) {
    Write-Report "`nRESULT: PARTIAL - connected and got replies, but no identification."
} else {
    Write-Report "`nRESULT: PARTIAL - connected, but the printer did not reply."
}
Save-Report
```

The first script only sends these commands (use the **Run** command of step 5: an editor's "Run" button cannot pass the printer address):

| Command | What it does |
|---|---|
| `~M601 S1` | Asks for the connection |
| `~M115` | Reads the model and firmware |
| `~M119` | Reads the state |
| `~M105` | Reads the temperatures |
| `~M27` | Reads the print progress |
| `~M602` | Releases the connection |

5. Dry run at home: run the command of step 5. **`RESULT: FAILED - cannot connect` is the expected answer here** (no printer): it proves Windows runs the script.

## 3. On the printer

1. Turn it on and wait for the home screen.
2. Open **Tools → About** (or **About**) and note the **firmware version**. Take a photo.
3. Go to **Tools → Setting → WiFi**. **Note whether Wi-Fi was ON or OFF**, so you can put it back.
4. Turn **WiFi ON**. Note the **IP address** and **port** shown on the screen, and any network name. Take a photo.

While Wi-Fi is on, the Dreamer **cannot print from the SD card**. That is why step 7 puts it back.

## 4. Connect the PC to the printer

Use the first option that matches what the printer shows.

### Option A: the printer's own hotspot (recommended, changes nothing)

1. On the PC, open the Wi-Fi list and connect to the printer's network. Depending on the version it is called **`Dreamer-LPB`**, **`USR-WiFi232-G2`**, or a similar name.
2. The default address is **`10.10.100.254`**, port **`8899`**. If the screen shows another address, use that one.
3. If the network asks for a password you don't have, ask the lab supervisor.

### Option B: the printer is already on the school Wi-Fi

Only if the screen already shows an address on the school network. Connect the PC to the **same** Wi-Fi and use that address with port `8899`. School networks often block devices from seeing each other: if it fails, use option A.

### Check that the PC can reach it

In PowerShell (replace the address if yours differs):

```powershell
Test-NetConnection 10.10.100.254 -Port 8899
```

You need `TcpTestSucceeded : True`. A ping failure alone does not matter.

### Optional: check with FlashPrint

**Print → Connect**, choose **Wi-Fi**, enter the IP address and port, then **Connect**. A status box with temperatures means the connection works. **Do not print.** Then **disconnect and close FlashPrint**: the printer accepts only **one connection at a time**.

## 5. Run the script

```powershell
cd "$([Environment]::GetFolderPath('Desktop'))\printer-test"
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\test-printer.ps1 -Ip 10.10.100.254 -Port 8899
```

`-ExecutionPolicy RemoteSigned` applies to this run only and lets Windows run a script you created yourself.

The result is also saved in `printer-test-result.txt`. A successful run looks like this (**example only**, your printer's wording may differ):

```
Connected.

>>> ~M115
CMD M115 Received.
Machine Type: Flashforge Dreamer
Firmware: ...
ok

...
RESULT: OK - the printer answered and identified itself.
```

| Result line | Meaning |
|---|---|
| `RESULT: OK` | The printer answers. Continue to step 6 |
| `RESULT: PARTIAL` | Connected, but unexpected or no replies. Send the result file |
| `RESULT: FAILED` | No connection. See "If something goes wrong" |

## 6. Test from the application

This proves that the **application's server** (inside Docker) can reach the printer, not just Windows. Stay on the printer's network.

```powershell
cd "$([Environment]::GetFolderPath('Desktop'))\I.E"
docker compose up -d
docker compose exec backend python -c "import socket,time; s=socket.create_connection(('10.10.100.254',8899),timeout=5); [(s.sendall(('~'+c+'\r\n').encode()), time.sleep(1), print(s.recv(2048).decode(errors='replace'))) for c in ['M601 S1','M115','M602']]; s.close()"
```

- **Success:** the same `Machine Type` reply as in step 5. The application can reach the printer.
- **`timed out` or `unreachable` while step 5 worked:** Docker cannot reach that network. Note the exact message; it is useful information.

## 7. Put the printer back

1. Close FlashPrint if it is open.
2. On the printer: **Tools → Setting → WiFi**. If Wi-Fi was **OFF** before, turn it **OFF**.
3. Reconnect the PC to its usual Wi-Fi.
4. Leave the printer as you found it.

## 8. Report back

Send these:

- [ ] Photo of the **About** screen (firmware version)
- [ ] Photo of the **WiFi** screen (address and port)
- [ ] Which option worked: **A** (hotspot) or **B** (school Wi-Fi), and the network name
- [ ] Result of `Test-NetConnection`: True / False
- [ ] The file `printer-test-result.txt`
- [ ] Output or error of step 6
- [ ] Did FlashPrint connect? (if tried)

The reply may contain the printer's serial number. Share it only with the project team.

## Extra scripts (optional)

Save them in the same `printer-test` folder, the same way as the first one. Both are read-only.

### `check-network.ps1`: why can't the PC reach the printer?

It sends nothing to the printer. It shows the network, the PC address and whether port 8899 is open, then a verdict.

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\check-network.ps1 -Ip 10.10.100.254
```

```powershell
# check-network.ps1 - why can (or can't) this PC reach the printer? Sends nothing to the printer.
param(
    [string]$Ip = '10.10.100.254',
    [int]$Port = 8899
)
$ErrorActionPreference = 'SilentlyContinue'
Write-Host "Checking the way to ${Ip}:$Port`n"

$profiles = Get-NetConnectionProfile
foreach ($p in $profiles) { Write-Host "Network      : $($p.Name)  ($($p.InterfaceAlias))" }
if (-not $profiles) { Write-Host 'Network      : none - the PC is not connected to any network' }

$addresses = @(Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' })
foreach ($a in $addresses) { Write-Host "PC address   : $($a.IPAddress)  ($($a.InterfaceAlias))" }

$prefix = ($Ip -split '\.')[0..2] -join '.'
$sameNetwork = [bool]($addresses | Where-Object { $_.IPAddress -like "$prefix.*" })
Write-Host "Same network : $(if ($sameNetwork) { 'yes' } else { "no PC address starts with $prefix." })"

$ping = Test-Connection -ComputerName $Ip -Count 1 -Quiet
Write-Host "Ping         : $(if ($ping) { 'answers' } else { 'no answer (not always a problem)' })"

$client = New-Object System.Net.Sockets.TcpClient
$open = $false
try {
    $pending = $client.BeginConnect($Ip, $Port, $null, $null)
    if ($pending.AsyncWaitHandle.WaitOne(5000)) { $client.EndConnect($pending); $open = $true }
} catch { $open = $false }
$client.Close()
Write-Host "Port $Port    : $(if ($open) { 'OPEN' } else { 'closed or unreachable' })`n"

if ($open) {
    Write-Host 'VERDICT: the printer can be reached. Run test-printer.ps1.'
} elseif (-not $sameNetwork) {
    Write-Host "VERDICT: connect the PC to the printer's Wi-Fi (or the same network), then check the address on the printer's screen."
} else {
    Write-Host 'VERDICT: same network but no answer. Check WiFi is ON, the address and port on the screen, close FlashPrint, turn off any VPN.'
}
```

### `watch-printer.ps1`: live follow-up (good for showing it to someone)

Run it only after `test-printer.ps1` returns `RESULT: OK`. It reads the state, temperatures and progress every 5 seconds, writes `printer-watch.csv`, and releases the connection at the end or with Ctrl+C. The printer allows one connection at a time, so close FlashPrint first.

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\watch-printer.ps1 -Ip 10.10.100.254 -Seconds 60
```

```powershell
# watch-printer.ps1 - live, read-only follow-up of the printer. Never heats, moves or prints.
# Stops after -Seconds (10 minutes at most) or with Ctrl+C, and releases the connection.
param(
    [string]$Ip = '10.10.100.254',
    [int]$Port = 8899,
    [ValidateRange(10, 600)][int]$Seconds = 60,
    [ValidateRange(2, 60)][int]$Every = 5
)
$ErrorActionPreference = 'Stop'
$logFile = Join-Path $PSScriptRoot 'printer-watch.csv'

$client = New-Object System.Net.Sockets.TcpClient
try {
    $pending = $client.BeginConnect($Ip, $Port, $null, $null)
    if (-not $pending.AsyncWaitHandle.WaitOne(5000)) { throw 'no answer within 5 seconds' }
    $client.EndConnect($pending)
} catch {
    Write-Host "Cannot connect to ${Ip}:$Port ($($_.Exception.Message)). Run check-network.ps1."
    $client.Close(); exit 1
}
$stream = $client.GetStream()

function Send-PrinterQuery([string]$Command) {
    $bytes = [Text.Encoding]::ASCII.GetBytes("~$Command`r`n")
    $stream.Write($bytes, 0, $bytes.Length)
    $buffer = New-Object byte[] 4096
    $reply = ''
    $limit = (Get-Date).AddSeconds(4)
    while ((Get-Date) -lt $limit) {
        if ($stream.DataAvailable) {
            $count = $stream.Read($buffer, 0, $buffer.Length)
            $reply += [Text.Encoding]::ASCII.GetString($buffer, 0, $count)
            if ($reply -match '(?m)^ok\s*$') { break }
        } else {
            Start-Sleep -Milliseconds 100
        }
    }
    return $reply.Trim()
}

# The useful line of a reply: everything except the "CMD ... Received." and "ok" lines.
function Get-ReplyText([string]$Reply) {
    $lines = $Reply -split "`r?`n" | Where-Object { $_ -and $_ -notmatch '^CMD ' -and $_.Trim() -ne 'ok' }
    if ($lines) { return (($lines | ForEach-Object { $_.Trim() }) -join ' | ') }
    return '(no reply)'
}

if (-not (Test-Path $logFile)) { 'time;state;temperatures;progress' | Set-Content -Path $logFile -Encoding utf8 }
Write-Host "Watching ${Ip}:$Port for $Seconds s (Ctrl+C to stop)`n"
try {
    $null = Send-PrinterQuery 'M601 S1'
    $end = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $end) {
        $status = Send-PrinterQuery 'M119'
        $state = if ($status -match 'MachineStatus:\s*(\S+)') { $Matches[1] } else { Get-ReplyText $status }
        $temperatures = Get-ReplyText (Send-PrinterQuery 'M105')
        $progress = Get-ReplyText (Send-PrinterQuery 'M27')
        $time = Get-Date -Format 'HH:mm:ss'
        Write-Host "$time  state: $state   temp: $temperatures   progress: $progress"
        "$time;$state;$temperatures;$progress" | Add-Content -Path $logFile -Encoding utf8
        Start-Sleep -Seconds $Every
    }
} catch {
    Write-Host "Communication stopped: $($_.Exception.Message)"
} finally {
    try { $null = Send-PrinterQuery 'M602'; Write-Host "`nConnection released." } catch { Write-Host "`nRelease not confirmed." }
    $client.Close()
    Write-Host "Saved: $logFile"
}
```

## If something goes wrong

| Problem | Try |
|---|---|
| No printer network in the Wi-Fi list | Check that **WiFi ON** is selected; restart the printer; move closer |
| `TcpTestSucceeded : False` | Confirm the PC is on the printer's network; check the address and port on the screen; turn off any VPN |
| Connects but `(no reply)` | Close FlashPrint and other programs using the printer, restart the printer, run again |
| Script "cannot be loaded" | Check the command includes `-ExecutionPolicy RemoteSigned` and that you saved the file yourself from Notepad. School PCs may forbid scripts: ask the supervisor |
| Script file opens as `.txt` | Rename it to end exactly in `.ps1` |
| `docker compose exec` says the service is not running | Run `docker compose ps`; see `INSTALLATION.md` |

## If a coding agent runs this test

- Follow this guide exactly. Do not send any printer command other than the six listed.
- Do not change the printer's settings, the application code, the database or the repository. Do not commit or push.
- Stop at the first unexpected situation and ask the person next to the printer.
- Finish with the report in step 8.

## Sources

- [Dreamer Series User Manual](https://www.treatstock.com/static/uploads/printers/FlashForgeDreamerManualEN.pdf) (pages 16–17): Wi-Fi menu, `Dreamer-LPB`, address `10.10.100.254:8899`, one connection at a time.
- [Dreamer User Guide](http://www.ideaz3d.com/wp-content/uploads/2017/11/FlashForgeDreamer_User_Guide.V.20170810.pdf) (pages 45–46, 56–60): `USR-WiFi232-G2`, warning on network settings, no SD printing while Wi-Fi is on.
- [Community monitoring script](https://gist.github.com/TheCataliasTNT2k/2569674124a42f7d387e8a10fec21ee0): text commands on port 8899. **Unofficial and not tested on our printer**; this test is what confirms them.

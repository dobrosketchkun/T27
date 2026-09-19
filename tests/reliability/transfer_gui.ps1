param([string]$CopyExe,[int]$GuestPort,[int]$HostPort,[string]$Work)
$ErrorActionPreference='Stop'
$source=Get-Content -LiteralPath (Join-Path $PSScriptRoot '../../hw/copy/gui.ps1') -Raw -Encoding UTF8
$source=$source.Replace('[void]$form.ShowDialog()', @'
function Pump {
    $until=[DateTime]::UtcNow.AddSeconds(45)
    while($script:job -and [DateTime]::UtcNow -lt $until){[Windows.Forms.Application]::DoEvents();Start-Sleep -Milliseconds 50}
    if($script:job){throw 'GUI operation timed out'}
}
$port.Value=$HostPort;$peer.Value=$GuestPort
$form.Show();[Windows.Forms.Application]::DoEvents();Pump
if($guestList.Items.Count -lt 1){throw ('Guest pane is empty: '+$log.Text)}
$hostBox.Text=$Work;Refresh-Host
$guiSource=Join-Path $Work 'gui.txt';[IO.File]::WriteAllText($guiSource,'sent from the host GUI')
Refresh-Host
foreach($item in $hostList.Items){if($item.Text -eq 'gui.txt'){$item.Selected=$true}}
$send.PerformClick();Pump
if(-not ($guestList.Items | Where-Object {$_.Text -eq 'gui.txt'})){throw ('Send button failed: '+$log.Text)}
$receiveFolder=Join-Path $Work 'gui-received';[void][IO.Directory]::CreateDirectory($receiveFolder)
$hostBox.Text=$receiveFolder;Refresh-Host
foreach($item in $guestList.Items){if($item.Text -eq 'gui.txt'){$item.Selected=$true}}
$receive.PerformClick();Pump
if([IO.File]::ReadAllText((Join-Path $receiveFolder 'gui.txt')) -ne 'sent from the host GUI'){throw 'Receive button failed'}
$bitmap=New-Object Drawing.Bitmap($form.Width,$form.Height)
$form.DrawToBitmap($bitmap,(New-Object Drawing.Rectangle(0,0,$form.Width,$form.Height)))
$bitmap.Save((Join-Path $Work 'host-gui.png'));$bitmap.Dispose()
$form.Close()
Write-Output 'ok: host GUI connects, browses, sends and receives through its actual buttons'
'@)
& ([scriptblock]::Create($source)) -CopyExe $CopyExe

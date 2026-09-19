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
$uiFolder=Join-Path $Work 'ui-folder';[void][IO.Directory]::CreateDirectory((Join-Path $uiFolder 'empty'))
[IO.File]::WriteAllText((Join-Path $uiFolder 'nested.txt'),'a nested GUI file')
Refresh-Host
foreach($item in $hostList.Items){if($item.Text -in @('gui.txt','ui-folder')){$item.Selected=$true}}
$send.PerformClick();Pump
if(-not ($guestList.Items | Where-Object {$_.Text -eq 'gui.txt'})){throw ('Send button failed: '+$log.Text)}
$receiveFolder=Join-Path $Work 'gui-received';[void][IO.Directory]::CreateDirectory($receiveFolder)
$hostBox.Text=$receiveFolder;Refresh-Host
foreach($item in $guestList.Items){if($item.Text -in @('gui.txt','ui-folder')){$item.Selected=$true}}
$receive.PerformClick();Pump
if([IO.File]::ReadAllText((Join-Path $receiveFolder 'gui.txt')) -ne 'sent from the host GUI'){throw 'Receive button failed'}
if(-not [IO.Directory]::Exists((Join-Path $receiveFolder 'ui-folder/empty'))){throw 'Empty GUI folder lost'}
if([IO.File]::ReadAllText((Join-Path $receiveFolder 'ui-folder/nested.txt')) -ne 'a nested GUI file'){throw 'Nested GUI file lost'}
$bitmap=New-Object Drawing.Bitmap($form.Width,$form.Height)
$form.DrawToBitmap($bitmap,(New-Object Drawing.Rectangle(0,0,$form.Width,$form.Height)))
$bitmap.Save((Join-Path $Work 'host-gui.png'));$bitmap.Dispose()
$hostBox.Text=$Work;Refresh-Host;$log.Clear()
foreach($item in $hostList.Items){if($item.Text -eq 'big.bin'){$item.Selected=$true}}
$send.PerformClick()
$until=[DateTime]::UtcNow.AddSeconds(30)
while($script:job -and -not $log.Text.Contains('words') -and [DateTime]::UtcNow -lt $until){
    [Windows.Forms.Application]::DoEvents();Start-Sleep -Milliseconds 50
}
if(-not $script:job -or -not $log.Text.Contains('words')){throw 'Large GUI upload did not start'}
$cancel.PerformClick();Pump
if($guestList.Items | Where-Object {$_.Text -eq 'big.bin' -or $_.Text.StartsWith('.pending-')}){throw 'GUI cancellation published an incomplete file'}
$form.Close()
Write-Output 'ok: host GUI connects, browses, sends/receives files and folders, and cancels an upload through its actual buttons'
'@)
& ([scriptblock]::Create($source)) -CopyExe $CopyExe

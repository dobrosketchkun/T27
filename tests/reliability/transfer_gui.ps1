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
$form.Show();[Windows.Forms.Application]::DoEvents()
if($script:job){throw 'Send screen must not browse or connect during startup'}
$guiSource=Join-Path $Work 'gui.txt';[IO.File]::WriteAllText($guiSource,'sent from the host GUI')
$uiFolder=Join-Path $Work 'ui-folder';[void][IO.Directory]::CreateDirectory((Join-Path $uiFolder 'empty'))
[IO.File]::WriteAllText((Join-Path $uiFolder 'nested.txt'),'a nested GUI file')
$other=Join-Path $Work 'elsewhere';[void][IO.Directory]::CreateDirectory($other)
$otherFile=Join-Path $other 'second.txt';[IO.File]::WriteAllText($otherFile,'another location')
# Exercise the same button handlers after the native picker returns selections.
$script:chosen=@($guiSource,$otherFile)
function Select-Local($folders,$multiple,$title){$script:lastPicker=@($folders,$multiple,$title);return $script:chosen}
$addFiles.PerformClick()
if($script:lastPicker[0] -or -not $script:lastPicker[1]){throw 'Add files must request native multiselect'}
$script:chosen=@($uiFolder);$addFolders.PerformClick()
if(-not $script:lastPicker[0] -or -not $script:lastPicker[1]){throw 'Add folders must request native folder multiselect'}
$addFolders.PerformClick()
if($packageList.Items.Count -ne 3){throw 'Duplicate paths must not be queued twice'}
$script:chosen=@();$addFiles.PerformClick()
if($packageList.Items.Count -ne 3){throw 'Cancelling the picker changed the package'}
$packageList.Items[1].Selected=$true;$remove.PerformClick()
if($packageList.Items.Count -ne 2){throw 'Remove selected failed'}
$script:chosen=@($otherFile);$addFiles.PerformClick()
$collision=Join-Path $other 'gui.txt';[IO.File]::WriteAllText($collision,'same basename, different source')
$script:chosen=@($collision);$addFiles.PerformClick();$send.PerformClick()
if($script:job -or -not $status.Text.Contains('same destination name')){throw 'Destination collision was not caught before sending'}
$longName=('n' * 211)+'.txt'
$packageList.Items[3].Text=$longName
$bitmap=New-Object Drawing.Bitmap($form.Width,$form.Height)
$form.DrawToBitmap($bitmap,(New-Object Drawing.Rectangle(0,0,$form.Width,$form.Height)))
$bitmap.Save((Join-Path $Work 'host-package.png'));$bitmap.Dispose()
$send.PerformClick();Pump
if(-not $log.Text.Contains('100%') -or -not $status.Text.Contains('100%')){throw 'Missing host percentage progress'}
if(@($packageList.Items | Where-Object {$_.SubItems[2].Text -ne 'Sent'}).Count){throw ('Package send failed: '+$log.Text)}
# Exercise both decisions in the actual conflict dialog.
$script:choices=New-Object System.Collections.Queue
$script:choices.Enqueue('Replace')
$script:choices.Enqueue('Rename')
$respond=New-Object Windows.Forms.Timer
$respond.Interval=100
$respond.Add_Tick({
    $dialog=[Windows.Forms.Application]::OpenForms | Where-Object {$_.Text -eq 'File already exists in T27'} | Select-Object -First 1
    if(-not $dialog){return}
    if(-not $script:choices.Count){$dialog.Close();return}
    $choice=$script:choices.Dequeue()
    if($choice -eq 'Rename'){
        $box=$dialog.Controls | Where-Object {$_ -is [Windows.Forms.TextBox]}
        $box.Text='another.txt'
    }
    $button=$dialog.Controls | Where-Object {$_.Text -eq $choice}
    $button.PerformClick()
})
$respond.Start()
$packageList.Items[0].SubItems[2].Text='Ready'
$packageList.Items[2].SubItems[2].Text='Ready'
[IO.File]::WriteAllText($guiSource,'updated from the host GUI')
$send.PerformClick();Pump
$respond.Stop();$respond.Dispose()
if($script:choices.Count -or $status.Text -notmatch '100%'){throw ('Conflict retry failed: '+$log.Text)}
$tabs.SelectedTab=$receiveTab;[Windows.Forms.Application]::DoEvents();Pump
if(-not ($guestList.Items | Where-Object {$_.Text -eq 'another.txt'})){throw 'Rename on conflict failed'}
if(-not ($guestList.Items | Where-Object {$_.Text -eq 'gui.txt'})){throw ('Guest files missing: '+$log.Text)}
if(-not ($guestList.Items | Where-Object {$_.Text -eq $longName})){throw 'Destination rename was not used'}
if(-not [IO.File]::Exists($collision)){throw 'Destination rename changed the Windows source'}
$receiveFolder=Join-Path $Work 'gui-received';[void][IO.Directory]::CreateDirectory($receiveFolder)
foreach($item in $guestList.Items){if($item.Text -in @('gui.txt','ui-folder','second.txt')){$item.Selected=$true}}
$script:chosen=@($receiveFolder);$receive.PerformClick();Pump
if(-not $script:lastPicker[0] -or $script:lastPicker[1]){throw 'Receive must use a native destination folder picker'}
if([IO.File]::ReadAllText((Join-Path $receiveFolder 'gui.txt')) -ne 'updated from the host GUI'){throw 'Receive button failed'}
if(-not [IO.Directory]::Exists((Join-Path $receiveFolder 'ui-folder/empty'))){throw 'Empty GUI folder lost'}
if([IO.File]::ReadAllText((Join-Path $receiveFolder 'ui-folder/nested.txt')) -ne 'a nested GUI file'){throw 'Nested GUI file lost'}
if([IO.File]::ReadAllText((Join-Path $receiveFolder 'second.txt')) -ne 'another location'){throw 'Mixed-location package lost a file'}
$tabs.SelectedTab=$sendTab;$clear.PerformClick();$log.Clear()
if($packageList.Items.Count){throw 'Clear package failed'}
$script:chosen=@((Join-Path $Work 'big.bin'));$addFiles.PerformClick();$send.PerformClick()
$until=[DateTime]::UtcNow.AddSeconds(30)
while($script:job -and $log.Text -notmatch '[1-9][0-9]?%' -and [DateTime]::UtcNow -lt $until){
    [Windows.Forms.Application]::DoEvents();Start-Sleep -Milliseconds 50
}
if(-not $script:job -or $log.Text -notmatch '[1-9][0-9]?%'){throw 'Large GUI upload did not start'}
$cancel.PerformClick();Pump
if($packageList.Items[0].SubItems[2].Text -ne 'Cancelled'){throw 'Cancelled item not kept in package'}
Refresh-Guest;Pump
if($guestList.Items | Where-Object {$_.Text -eq 'big.bin' -or $_.Text.StartsWith('.pending-')}){throw 'GUI cancellation published an incomplete file'}
$form.Close()
Write-Output 'ok: mixed-location package, native picker contracts, deduplication, remove/clear, send/receive and cancellation'
'@)
& ([scriptblock]::Create($source)) -CopyExe $CopyExe

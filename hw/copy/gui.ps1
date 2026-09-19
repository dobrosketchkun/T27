param([Parameter(Mandatory=$true)][string]$CopyExe)
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()
$ErrorActionPreference = 'Stop'
$script:job = $null
$script:queue = New-Object System.Collections.Queue
$script:guestPath = '/workspace'
$script:hostPath = [Environment]::GetFolderPath('MyDocuments')
$script:refreshing = $false

$form = New-Object Windows.Forms.Form
$form.Text = 'File Transfer - T27'
$form.Size = New-Object Drawing.Size(1080,720)
$form.MinimumSize = New-Object Drawing.Size(850,600)
$form.StartPosition = 'CenterScreen'
$form.Font = New-Object Drawing.Font('Segoe UI',10)
$form.BackColor = [Drawing.Color]::FromArgb(245,247,250)
$layout = New-Object Windows.Forms.TableLayoutPanel
$layout.Dock = 'Fill'; $layout.Padding = New-Object Windows.Forms.Padding(18)
$layout.ColumnCount = 1; $layout.RowCount = 7
foreach ($h in @(38,32,40,0,48,28,100)) {
    $style = New-Object Windows.Forms.RowStyle
    if ($h -eq 0) { $style.SizeType = 'Percent'; $style.Height = 100 }
    else { $style.SizeType = 'Absolute'; $style.Height = $h }
    [void]$layout.RowStyles.Add($style)
}
$form.Controls.Add($layout)
function Label($text) {
    $c = New-Object Windows.Forms.Label; $c.Text = $text; $c.Dock = 'Fill'; $c.TextAlign = 'MiddleLeft'; return $c
}
$title = Label 'Move files and folders between Windows and T27'
$title.Font = New-Object Drawing.Font('Segoe UI',16,[Drawing.FontStyle]::Bold)
$layout.Controls.Add($title,0,0)
$layout.Controls.Add((Label 'First open File Transfer in the guest launcher. Existing names are kept; rename items before transferring.'),0,1)
$connection = New-Object Windows.Forms.FlowLayoutPanel; $connection.Dock = 'Fill'
$layout.Controls.Add($connection,0,2)
function Button($parent,$text,$action) {
    $b = New-Object Windows.Forms.Button; $b.Text = $text; $b.AutoSize = $true; $b.Height = 32
    $b.Add_Click($action); [void]$parent.Controls.Add($b); return $b
}
[void]$connection.Controls.Add((New-Object Windows.Forms.Label -Property @{Text='Guest UDP port';AutoSize=$true;Padding=(New-Object Windows.Forms.Padding(0,7,0,0))}))
$peer = New-Object Windows.Forms.NumericUpDown; $peer.Minimum=1; $peer.Maximum=65535; $peer.Value=9001; $peer.Width=85
$connection.Controls.Add($peer)
[void]$connection.Controls.Add((New-Object Windows.Forms.Label -Property @{Text='Host UDP port';AutoSize=$true;Padding=(New-Object Windows.Forms.Padding(8,7,0,0))}))
$port = New-Object Windows.Forms.NumericUpDown; $port.Minimum=1; $port.Maximum=65535; $port.Value=9002; $port.Width=85
$connection.Controls.Add($port)
$connect = Button $connection 'Connect / Refresh' { Refresh-Guest }
$panes = New-Object Windows.Forms.TableLayoutPanel; $panes.Dock='Fill'; $panes.ColumnCount=2
[void]$panes.ColumnStyles.Add((New-Object Windows.Forms.ColumnStyle('Percent',50)))
[void]$panes.ColumnStyles.Add((New-Object Windows.Forms.ColumnStyle('Percent',50)))
$layout.Controls.Add($panes,0,3)
function Pane($name,$column) {
    $p = New-Object Windows.Forms.TableLayoutPanel; $p.Dock='Fill'; $p.RowCount=4; $p.ColumnCount=1
    foreach($h in @(28,32,38,0)) {
        $r = New-Object Windows.Forms.RowStyle
        if($h -eq 0){$r.SizeType='Percent';$r.Height=100}else{$r.SizeType='Absolute';$r.Height=$h}
        [void]$p.RowStyles.Add($r)
    }
    $p.Controls.Add((Label $name),0,0)
    $path = New-Object Windows.Forms.TextBox; $path.Dock='Fill'; $p.Controls.Add($path,0,1)
    $bar = New-Object Windows.Forms.FlowLayoutPanel; $bar.Dock='Fill'; $p.Controls.Add($bar,0,2)
    $list = New-Object Windows.Forms.ListView; $list.Dock='Fill'; $list.View='Details'; $list.FullRowSelect=$true
    $list.HideSelection=$false; $list.MultiSelect=$true
    [void]$list.Columns.Add('Name',270); [void]$list.Columns.Add('Kind',80)
    $p.Controls.Add($list,0,3); $panes.Controls.Add($p,$column,0)
    return @($path,$bar,$list)
}
$hostBox,$hostBar,$hostList = Pane 'This computer' 0
$guestBox,$guestBar,$guestList = Pane 'T27' 1
$hostBox.Text=$script:hostPath; $guestBox.Text=$script:guestPath
$hostUp = Button $hostBar 'Up' { $p=Split-Path -Parent $script:hostPath; if($p){$hostBox.Text=$p;Refresh-Host} }
$hostChoose = Button $hostBar 'Choose folder...' {
    $d=New-Object Windows.Forms.FolderBrowserDialog; $d.SelectedPath=$script:hostPath
    if($d.ShowDialog($form) -eq 'OK'){$hostBox.Text=$d.SelectedPath;Refresh-Host};$d.Dispose()
}
$hostRefresh = Button $hostBar 'Refresh' { Refresh-Host }
$guestUp = Button $guestBar 'Up' {
    $p=$script:guestPath.TrimEnd('/');$at=$p.LastIndexOf('/'); if($at -gt 0){$guestBox.Text=$p.Substring(0,$at)}else{$guestBox.Text='/'};Refresh-Guest
}
$guestRefresh = Button $guestBar 'Open folder' { Refresh-Guest }
$hostBox.Add_KeyDown({if($_.KeyCode -eq 'Enter'){$_.SuppressKeyPress=$true;Refresh-Host}})
$guestBox.Add_KeyDown({if($_.KeyCode -eq 'Enter'){$_.SuppressKeyPress=$true;Refresh-Guest}})
$actions=New-Object Windows.Forms.FlowLayoutPanel; $actions.Dock='Fill';$layout.Controls.Add($actions,0,4)
$send=Button $actions 'Send to T27 >' { Transfer $true }
$receive=Button $actions '< Receive from T27' { Transfer $false }
$cancel=Button $actions 'Cancel transfer' { Cancel-Job }
$cancel.Enabled=$false
$mode=New-Object Windows.Forms.ComboBox; $mode.DropDownStyle='DropDownList';$mode.Width=245
[void]$mode.Items.Add('Raw files (images, binary, UTF-8)');[void]$mode.Items.Add('Convert native text <-> UTF-8');[void]$mode.Items.Add('Native T27 words (lossless)');$mode.SelectedIndex=0;$actions.Controls.Add($mode)
$status=Label 'Choose a host folder, then connect to the guest.';$layout.Controls.Add($status,0,5)
$log=New-Object Windows.Forms.TextBox; $log.Multiline=$true;$log.ReadOnly=$true;$log.ScrollBars='Vertical';$log.Dock='Fill';$layout.Controls.Add($log,0,6)
function Log($text){$log.AppendText($text+"`r`n")}
function Busy($value){
    foreach($c in @($send,$receive,$connect,$guestUp,$guestRefresh,$guestBox,$hostChoose,$hostRefresh,$hostUp,$hostBox,$port,$peer,$mode,$hostList,$guestList)){$c.Enabled=-not $value}
    $cancel.Enabled=$value
}
function Refresh-Host {
    try{
        $p=Get-Item -LiteralPath $hostBox.Text
        if(-not $p.PSIsContainer){throw 'Select a folder'}
        $script:hostPath=$p.FullName;$hostBox.Text=$script:hostPath;$hostList.Items.Clear()
        foreach($f in (Get-ChildItem -LiteralPath $script:hostPath | Sort-Object @{Expression={$_.PSIsContainer};Descending=$true},Name)){
            $item=New-Object Windows.Forms.ListViewItem($f.Name)
            [void]$item.SubItems.Add($(if($f.PSIsContainer){'Folder'}else{'File'}));$item.Tag=$f.FullName
            [void]$hostList.Items.Add($item)
        }
    }catch{$status.Text=$_.Exception.Message}
}
function Quote-Arg([string]$arg){
    # Windows argv quoting, including trailing backslashes and literal quotes.
    return '"'+[regex]::Replace([regex]::Replace($arg,'(\\*)"','$1$1\"'),'(\\+)$','$1$1')+'"'
}
function Start-Job($arguments,$listing){
    $psi=New-Object Diagnostics.ProcessStartInfo
    $psi.FileName=$CopyExe;$psi.UseShellExecute=$false;$psi.CreateNoWindow=$true
    $psi.RedirectStandardOutput=$true;$psi.RedirectStandardError=$true
    $psi.StandardOutputEncoding=[Text.Encoding]::UTF8;$psi.StandardErrorEncoding=[Text.Encoding]::UTF8
    $all=@('--port',[string]$port.Value,'--peer',[string]$peer.Value)+$arguments
    $psi.Arguments=($all | ForEach-Object {Quote-Arg $_}) -join ' '
    $proc=New-Object Diagnostics.Process;$proc.StartInfo=$psi
    [void]$proc.Start()
    $script:job=@{Process=$proc;Output=$proc.StandardOutput.ReadLineAsync();Error=$proc.StandardError.ReadToEndAsync();Listing=$listing;Lines=(New-Object System.Collections.Generic.List[string])}
    Busy $true;$status.Text='Working...';$script:refreshing=$listing
}
function Refresh-Guest {
    if($script:job){return}
    $script:guestPath=$guestBox.Text
    Start-Job @('--entries',('t27:'+$script:guestPath)) $true
}
function Transfer($sending){
    if($script:job){return}
    $selection=if($sending){$hostList.SelectedItems}else{$guestList.SelectedItems}
    if($selection.Count -eq 0){$status.Text='Select one or more files or folders first.';return}
    $script:queue.Clear()
    foreach($item in $selection){
        $args=@('--recursive');if($mode.SelectedIndex -eq 1){$args+='--text'};if($mode.SelectedIndex -eq 2){$args+='--words'}
        if($sending){$args+=@([string]$item.Tag,('t27:'+$script:guestPath.TrimEnd('/')+'/'+$item.Text))}
        else{$args+=@(('t27:'+$script:guestPath.TrimEnd('/')+'/'+$item.Text),(Join-Path $script:hostPath $item.Text))}
        $script:queue.Enqueue($args)
    }
    Next-Transfer
}
function Next-Transfer {
    if($script:queue.Count -gt 0){Start-Job ($script:queue.Dequeue()) $false}
    else{Busy $false;Refresh-Host;Refresh-Guest}
}
function Cancel-Job {
    $script:queue.Clear()
    if($script:job){if(-not $script:job.Process.HasExited){$script:job.Process.Kill()};$script:job.Process.WaitForExit();$script:job.Process.Dispose();$script:job=$null}
    Busy $false;$status.Text='Cancelled. Completed files remain; incomplete guest files stay unpublished.'
    Log $status.Text
    if(-not $script:closing){Start-Job @('--abort') $false}
}
$hostList.Add_DoubleClick({if($hostList.SelectedItems.Count -eq 1 -and $hostList.SelectedItems[0].SubItems[1].Text -eq 'Folder'){$hostBox.Text=$hostList.SelectedItems[0].Tag;Refresh-Host}})
$guestList.Add_DoubleClick({if($guestList.SelectedItems.Count -eq 1 -and $guestList.SelectedItems[0].SubItems[1].Text -eq 'Folder'){$guestBox.Text=$script:guestPath.TrimEnd('/')+'/'+$guestList.SelectedItems[0].Text;Refresh-Guest}})
$timer=New-Object Windows.Forms.Timer;$timer.Interval=80
$timer.Add_Tick({
    if(-not $script:job){return}
    $j=$script:job
    while($j.Output -and $j.Output.IsCompleted){
        $line=$j.Output.Result
        if($null -eq $line){$j.Output=$null;break}
        if($j.Listing){$j.Lines.Add($line)}else{Log $line;$status.Text=$line}
        $j.Output=$j.Process.StandardOutput.ReadLineAsync()
    }
    if($j.Process.HasExited -and -not $j.Output -and $j.Error.IsCompleted){
        $code=$j.Process.ExitCode;$errorText=$j.Error.Result
        if($code -eq 0 -and $j.Listing){
            $guestList.Items.Clear()
            foreach($line in $j.Lines){
                $item=New-Object Windows.Forms.ListViewItem($line.TrimEnd('/'))
                [void]$item.SubItems.Add($(if($line.EndsWith('/')){'Folder'}else{'File'}));[void]$guestList.Items.Add($item)
            }
            $status.Text='Connected. Select files or folders, then Send or Receive.'
        }elseif($code -ne 0){$script:queue.Clear();Log $errorText;$status.Text='Transfer failed. See details below; existing files were kept.'}
        else{Log 'Transfer complete.';$status.Text='Transfer complete.'}
        $wasListing=$j.Listing;$j.Process.Dispose();$script:job=$null;Busy $false
        if(-not $wasListing -and $code -eq 0){Next-Transfer}
    }
})
$form.Add_FormClosing({$script:closing=$true;if($script:job){Cancel-Job};$timer.Stop()})
$form.Add_Shown({Refresh-Host;Refresh-Guest})
$timer.Start()
[void]$form.ShowDialog()
$timer.Dispose();$form.Dispose()

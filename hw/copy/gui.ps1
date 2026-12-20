param([Parameter(Mandatory=$true)][string]$CopyExe, [int]$NameLimit = 215)
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
Add-Type -ReferencedAssemblies System.Windows.Forms -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;

// Windows Common Item Dialog, including its modern multi-select folder mode.
public static class TransferPicker {
    [ComImport, Guid("DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7")]
    class FileOpenDialog {}
    [ComImport, Guid("D57C7288-D4AD-4768-BE02-9D969532D960"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IFileOpenDialog {
        [PreserveSig] int Show(IntPtr owner);
        void SetFileTypes(uint count, IntPtr types);
        void SetFileTypeIndex(uint index);
        void GetFileTypeIndex(out uint index);
        void Advise(IntPtr events, out uint cookie);
        void Unadvise(uint cookie);
        void SetOptions(uint options);
        void GetOptions(out uint options);
        void SetDefaultFolder(IntPtr item);
        void SetFolder(IntPtr item);
        void GetFolder(out IShellItem item);
        void GetCurrentSelection(out IShellItem item);
        void SetFileName([MarshalAs(UnmanagedType.LPWStr)] string name);
        void GetFileName(out IntPtr name);
        void SetTitle([MarshalAs(UnmanagedType.LPWStr)] string title);
        void SetOkButtonLabel([MarshalAs(UnmanagedType.LPWStr)] string label);
        void SetFileNameLabel([MarshalAs(UnmanagedType.LPWStr)] string label);
        void GetResult(out IShellItem item);
        void AddPlace(IntPtr item, uint placement);
        void SetDefaultExtension([MarshalAs(UnmanagedType.LPWStr)] string extension);
        void Close(int result);
        void SetClientGuid(ref Guid guid);
        void ClearClientData();
        void SetFilter(IntPtr filter);
        void GetResults(out IShellItemArray items);
        void GetSelectedItems(out IShellItemArray items);
    }
    [ComImport, Guid("43826D1E-E718-42EE-BC55-A1E261C37BFE"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IShellItem {
        void BindToHandler(IntPtr context, ref Guid handler, ref Guid iid, out IntPtr result);
        void GetParent(out IShellItem parent);
        void GetDisplayName(uint kind, out IntPtr name);
        void GetAttributes(uint mask, out uint attributes);
        void Compare(IShellItem other, uint hint, out int order);
    }
    [ComImport, Guid("B63EA76D-1F85-456F-A19C-48159EFA858B"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IShellItemArray {
        void BindToHandler(IntPtr context, ref Guid handler, ref Guid iid, out IntPtr result);
        void GetPropertyStore(uint flags, ref Guid iid, out IntPtr store);
        void GetPropertyDescriptionList(IntPtr key, ref Guid iid, out IntPtr list);
        void GetAttributes(uint flags, uint mask, out uint attributes);
        void GetCount(out uint count);
        void GetItemAt(uint index, out IShellItem item);
        void EnumItems(out IntPtr enumerator);
    }
    sealed class Owner : System.Windows.Forms.IWin32Window {
        public IntPtr Handle { get; private set; }
        public Owner(IntPtr handle) { Handle = handle; }
    }
    public static string[] Select(IntPtr owner, bool folders, bool multiple, string title) {
        if (!folders) {
            using (var picker = new System.Windows.Forms.OpenFileDialog()) {
                picker.AutoUpgradeEnabled = true;
                picker.Multiselect = multiple;
                picker.CheckFileExists = true;
                picker.RestoreDirectory = true;
                picker.Title = title;
                var selection = owner == IntPtr.Zero ? picker.ShowDialog() : picker.ShowDialog(new Owner(owner));
                return selection == System.Windows.Forms.DialogResult.OK ? picker.FileNames : new string[0];
            }
        }
        var dialog = (IFileOpenDialog)new FileOpenDialog();
        IShellItemArray items = null;
        try {
            uint options;
            dialog.GetOptions(out options);
            // Force filesystem paths, require existing selections, preserve current directory.
            options |= 0x40 | 0x800 | 0x1000 | 0x8;
            if (folders) options |= 0x20;
            if (multiple) options |= 0x200;
            dialog.SetOptions(options);
            dialog.SetTitle(title);
            dialog.SetOkButtonLabel(folders && !multiple ? "Choose destination" : "Add to package");
            int result = dialog.Show(owner);
            if (result == unchecked((int)0x800704C7)) return new string[0];
            Marshal.ThrowExceptionForHR(result);
            dialog.GetResults(out items);
            uint count; items.GetCount(out count);
            var paths = new List<string>();
            for (uint i = 0; i < count; ++i) {
                IShellItem item; items.GetItemAt(i, out item);
                IntPtr name = IntPtr.Zero;
                try {
                    item.GetDisplayName(0x80058000, out name); // SIGDN_FILESYSPATH
                    paths.Add(Marshal.PtrToStringUni(name));
                } finally {
                    if (name != IntPtr.Zero) Marshal.FreeCoTaskMem(name);
                    Marshal.ReleaseComObject(item);
                }
            }
            return paths.ToArray();
        } finally {
            if (items != null) Marshal.ReleaseComObject(items);
            Marshal.ReleaseComObject(dialog);
        }
    }
}
'@
[System.Windows.Forms.Application]::EnableVisualStyles()
$ErrorActionPreference = 'Stop'
$script:job = $null
$script:queue = New-Object System.Collections.Queue
$script:guestPath = '/workspace'
$script:closing = $false
$form = New-Object Windows.Forms.Form
$form.Text = 'File Transfer - T27'
$form.Size = New-Object Drawing.Size(980,720)
$form.MinimumSize = New-Object Drawing.Size(860,640)
$form.StartPosition = 'CenterScreen'
$form.Font = New-Object Drawing.Font('Segoe UI',10)
$form.BackColor = [Drawing.Color]::FromArgb(245,247,250)
function Label($text) {
    $c=New-Object Windows.Forms.Label; $c.Text=$text; $c.Dock='Fill'; $c.TextAlign='MiddleLeft'; return $c
}
function Button($parent,$text,$action) {
    $b=New-Object Windows.Forms.Button; $b.Text=$text; $b.AutoSize=$true; $b.Height=32
    $b.Add_Click($action); [void]$parent.Controls.Add($b); return $b
}
function Rows($heights) {
    $p=New-Object Windows.Forms.TableLayoutPanel; $p.Dock='Fill'; $p.ColumnCount=1; $p.RowCount=$heights.Count
    foreach($h in $heights) {
        $r=New-Object Windows.Forms.RowStyle
        if($h -eq 0){$r.SizeType='Percent';$r.Height=100}else{$r.SizeType='Absolute';$r.Height=$h}
        [void]$p.RowStyles.Add($r)
    }
    return $p
}
function Bar { $p=New-Object Windows.Forms.FlowLayoutPanel; $p.Dock='Fill'; return $p }
$layout=Rows @(42,32,0,40,28,80);$layout.Padding=New-Object Windows.Forms.Padding(18);$form.Controls.Add($layout)
$title=Label 'A package of files for T27';$title.Font=New-Object Drawing.Font('Segoe UI',18,[Drawing.FontStyle]::Bold)
$layout.Controls.Add($title,0,0)
$layout.Controls.Add((Label 'Add files and folders from anywhere on Windows, then send them together.'),0,1)
$tabs=New-Object Windows.Forms.TabControl;$tabs.Dock='Fill';$layout.Controls.Add($tabs,0,2)
$sendTab=New-Object Windows.Forms.TabPage;$sendTab.Text='Send to T27';$sendTab.Padding=New-Object Windows.Forms.Padding(10)
$receiveTab=New-Object Windows.Forms.TabPage;$receiveTab.Text='Receive from T27';$receiveTab.Padding=New-Object Windows.Forms.Padding(10)
$settingsTab=New-Object Windows.Forms.TabPage;$settingsTab.Text='Connection';$settingsTab.Padding=New-Object Windows.Forms.Padding(10)
$tabs.TabPages.AddRange(@($sendTab,$receiveTab,$settingsTab))
$sendLayout=Rows @(40,0,28,32,40);$sendTab.Controls.Add($sendLayout)
$packageBar=Bar;$sendLayout.Controls.Add($packageBar,0,0)
$addFiles=Button $packageBar 'Add files...' { Pick-Package $false }
$addFolders=Button $packageBar 'Add folders...' { Pick-Package $true }
$remove=Button $packageBar 'Remove selected' { foreach($item in @($packageList.SelectedItems)){$packageList.Items.Remove($item)};Package-Count }
$clear=Button $packageBar 'Clear package' {$packageList.Items.Clear();Package-Count}
$packageList=New-Object Windows.Forms.ListView;$packageList.Dock='Fill';$packageList.View='Details';$packageList.FullRowSelect=$true
$packageList.HideSelection=$false;$packageList.MultiSelect=$true;$packageList.LabelEdit=$true;$packageList.AllowDrop=$true
$packageList.ShowItemToolTips=$true
[void]$packageList.Columns.Add('Name in T27 (F2 to rename)',230)
[void]$packageList.Columns.Add('From',410)
[void]$packageList.Columns.Add('Status',135)
$sendLayout.Controls.Add($packageList,0,1)
$packageHint=Label 'Empty package. Add files or folders, or drop them here from Explorer.';$sendLayout.Controls.Add($packageHint,0,2)
$destLabel=Label 'Destination folder in T27';$sendLayout.Controls.Add($destLabel,0,3)
$destination=New-Object Windows.Forms.TextBox;$destination.Dock='Fill';$destination.Text='/workspace';$sendLayout.Controls.Add($destination,0,4)
$receiveLayout=Rows @(28,32,40,0,36);$receiveTab.Controls.Add($receiveLayout)
$receiveLayout.Controls.Add((Label 'Browse the guest, select items, then choose a Windows destination.'),0,0)
$guestBox=New-Object Windows.Forms.TextBox;$guestBox.Dock='Fill';$guestBox.Text='/workspace';$receiveLayout.Controls.Add($guestBox,0,1)
$guestBar=Bar;$receiveLayout.Controls.Add($guestBar,0,2)
$guestUp=Button $guestBar 'Up' {
    $p=$script:guestPath.TrimEnd('/');$at=$p.LastIndexOf('/');if($at -gt 0){$guestBox.Text=$p.Substring(0,$at)}else{$guestBox.Text='/'};Refresh-Guest
}
$guestRefresh=Button $guestBar 'Open / Refresh' {Refresh-Guest}
$guestList=New-Object Windows.Forms.ListView;$guestList.Dock='Fill';$guestList.View='Details';$guestList.FullRowSelect=$true;$guestList.HideSelection=$false;$guestList.MultiSelect=$true
[void]$guestList.Columns.Add('Name',520);[void]$guestList.Columns.Add('Kind',120);$receiveLayout.Controls.Add($guestList,0,3)
$receive=New-Object Windows.Forms.Button;$receive.Text='Receive selected...';$receive.Dock='Left';$receive.Width=200;$receive.Add_Click({Pick-Receive});$receiveLayout.Controls.Add($receive,0,4)
$connection=Rows @(32,32,40,40,0);$settingsTab.Controls.Add($connection)
$connection.Controls.Add((Label 'Open File Transfer in the guest launcher before sending or receiving.'),0,0)
$connection.Controls.Add((Label 'Normal desktop sessions connect locally using these defaults.'),0,1)
$portBar=Bar;$connection.Controls.Add($portBar,0,2)
foreach($text in @('Guest UDP port','Host UDP port')) {
    $l=New-Object Windows.Forms.Label;$l.Text=$text;$l.AutoSize=$true;$l.Padding=New-Object Windows.Forms.Padding(0,7,0,0);$portBar.Controls.Add($l)
    $n=New-Object Windows.Forms.NumericUpDown;$n.Minimum=1;$n.Maximum=65535;$n.Width=90;$portBar.Controls.Add($n)
    if($text -eq 'Guest UDP port'){$peer=$n;$peer.Value=9001}else{$port=$n;$port.Value=9002}
}
$connection.Controls.Add((Label 'Existing destination names are kept. Folder transfers include all nested files.'),0,3)
$actions=Bar;$layout.Controls.Add($actions,0,3)
$send=Button $actions 'Send package' {Send-Package}
$cancel=Button $actions 'Cancel transfer' {Cancel-Job};$cancel.Enabled=$false
$mode=New-Object Windows.Forms.ComboBox;$mode.DropDownStyle='DropDownList';$mode.Width=255
[void]$mode.Items.Add('Raw files (images, binary, UTF-8)');[void]$mode.Items.Add('Convert native text <-> UTF-8');[void]$mode.Items.Add('Native T27 words (lossless)');[void]$mode.Items.Add('Packed binary (DOOM WAD)');$mode.SelectedIndex=0;$actions.Controls.Add($mode)
$status=Label 'Open File Transfer inside T27, then add items to your package.';$layout.Controls.Add($status,0,4)
$log=New-Object Windows.Forms.TextBox;$log.Multiline=$true;$log.ReadOnly=$true;$log.ScrollBars='Vertical';$log.Dock='Fill';$layout.Controls.Add($log,0,5)
function Log($text){$log.AppendText($text+"`r`n")}
function Package-Count {
    $count=$packageList.Items.Count
    $packageHint.Text=if($count){"$count items in this package. Folders include their contents; F2 edits the destination name."}else{'Empty package. Add files or folders, or drop them here from Explorer.'}
}
function Add-Package($paths) {
    $known=New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
    foreach($existing in $packageList.Items){[void]$known.Add([string]$existing.Tag)}
    $packageList.BeginUpdate()
    try { foreach($path in $paths) {
        try {
            $full=[IO.Path]::GetFullPath($path)
            if(-not $known.Add($full)){continue}
            # Inspect only the selected root. Never enumerate a directory on the UI thread.
            $attributes=[IO.File]::GetAttributes($full)
            $name=[IO.Path]::GetFileName($full.TrimEnd('\','/'))
            if(-not $name -or $name.EndsWith(':')){throw 'Select a folder inside the drive, rather than the drive itself.'}
            $item=New-Object Windows.Forms.ListViewItem($name)
            [void]$item.SubItems.Add($full);[void]$item.SubItems.Add('Ready');$item.Tag=$full;$item.ToolTipText=$full
            [void]$packageList.Items.Add($item)
        }catch{Log $_.Exception.Message;$status.Text='Could not add an item. See details below.'}
    }} finally {$packageList.EndUpdate()}
    Package-Count
}
function Select-Local($folders,$multiple,$title) { return [TransferPicker]::Select($form.Handle,$folders,$multiple,$title) }
function Pick-Package($folders) {
    try {$title=if($folders){'Add folders to package'}else{'Add files to package'};Add-Package @(Select-Local $folders $true $title)}
    catch{Log $_.Exception.Message;$status.Text='The Windows picker could not open.'}
}
$packageList.Add_DragEnter({if(-not $script:job -and $_.Data.GetDataPresent([Windows.Forms.DataFormats]::FileDrop)){$_.Effect='Copy'}})
$packageList.Add_DragDrop({if(-not $script:job){Add-Package ($_.Data.GetData([Windows.Forms.DataFormats]::FileDrop))}})
$packageList.Add_KeyDown({if($_.KeyCode -eq 'F2' -and $packageList.SelectedItems.Count -eq 1){$packageList.SelectedItems[0].BeginEdit()}})
$packageList.Add_AfterLabelEdit({
    if($null -ne $_.Label){
        if(-not $_.Label.Trim() -or $_.Label.IndexOfAny([char[]]'\/') -ge 0){$_.CancelEdit=$true}
        elseif($_.Label -ne $packageList.Items[$_.Item].Text){$packageList.Items[$_.Item].SubItems[2].Text='Ready'}
    }
})
function Busy($value) {
    foreach($c in @($send,$receive,$addFiles,$addFolders,$remove,$clear,$destination,$guestUp,$guestRefresh,$guestBox,$port,$peer,$mode,$packageList,$guestList)){$c.Enabled=-not $value}
    $cancel.Enabled=$value
}
function Quote-Arg([string]$arg){
    # Windows argv quoting, including trailing backslashes and literal quotes.
    return '"'+[regex]::Replace([regex]::Replace($arg,'(\\*)"','$1$1\"'),'(\\+)$','$1$1')+'"'
}

function Start-Job($arguments,$kind,$item=$null) {
    $psi=New-Object Diagnostics.ProcessStartInfo
    $psi.FileName=$CopyExe;$psi.UseShellExecute=$false;$psi.CreateNoWindow=$true
    $psi.RedirectStandardOutput=$true;$psi.RedirectStandardError=$true
    $psi.StandardOutputEncoding=[Text.Encoding]::UTF8;$psi.StandardErrorEncoding=[Text.Encoding]::UTF8
    $all=@('--port',[string]$port.Value,'--peer',[string]$peer.Value)+$arguments
    $psi.Arguments=($all | ForEach-Object {Quote-Arg $_}) -join ' '
    $proc=New-Object Diagnostics.Process;$proc.StartInfo=$psi
    try {[void]$proc.Start()}catch{Log $_.Exception.Message;$status.Text='Could not start transfer.';$script:queue.Clear();Busy $false;return}
    $script:job=@{Args=$arguments;Process=$proc;Output=$proc.StandardOutput.ReadLineAsync();Error=$proc.StandardError.ReadToEndAsync();Kind=$kind;Item=$item;Lines=(New-Object System.Collections.Generic.List[string])}
    if($item){$item.SubItems[2].Text='Sending'}
    Busy $true;$status.Text=if($kind -eq 'list'){'Reading guest folder...'}else{'Transferring...'}
}
function Refresh-Guest {
    if($script:job){return};$script:guestPath=$guestBox.Text
    Start-Job @('--entries',('t27:'+$script:guestPath)) 'list'
}
function Format-Args {
    $result=@('--recursive');if($mode.SelectedIndex -eq 1){$result+='--text'};if($mode.SelectedIndex -eq 2){$result+='--words'};if($mode.SelectedIndex -eq 3){$result+='--packed'};return $result
}
function Resolve-Conflict($item,$target) {
    $dialog=New-Object Windows.Forms.Form
    $dialog.Text='File already exists in T27'
    $dialog.StartPosition='CenterParent'
    $dialog.FormBorderStyle='FixedDialog'
    $dialog.MaximizeBox=$false
    $dialog.MinimizeBox=$false
    $dialog.ClientSize=New-Object Drawing.Size(510,178)
    $label=New-Object Windows.Forms.Label
    $label.SetBounds(12,12,486,70)
    $label.AutoEllipsis=$true
    $label.Text="Choose another name or replace the file. To replace it, first click Allow replacements in T27 File Transfer.`r`n$target"
    $name=New-Object Windows.Forms.TextBox
    $name.SetBounds(12,86,486,28)
    $name.Text=$item.Text
    $dialog.Controls.AddRange(@($label,$name))
    $x=150
    foreach($action in @('Rename','Replace','Cancel')){
        $button=New-Object Windows.Forms.Button
        $button.Text=$action
        $button.SetBounds($x,128,110,34)
        $button.Add_Click({$dialog.Tag=$this.Text;$dialog.Close()})
        $dialog.Controls.Add($button)
        if($action -eq 'Cancel'){$dialog.CancelButton=$button}
        $x+=118
    }
    try {
        [void]$dialog.ShowDialog($form)
        if($dialog.Tag -eq 'Rename' -and $name.Text.Trim() -and $name.Text -cne $item.Text){
            $item.Text=$name.Text
            return 'Rename'
        }
        if($dialog.Tag -eq 'Replace'){return 'Replace'}
        return 'Cancel'
    } finally {$dialog.Dispose()}
}
function Send-Package {
    if($script:job){return}
    $pending=@($packageList.Items | Where-Object {$_.SubItems[2].Text -ne 'Sent'})
    if(-not $pending.Count){$status.Text='Add files or folders to send first.';return}
    $names=New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::Ordinal)
    foreach($item in $pending){
        if(-not $names.Add($item.Text)){$status.Text='Two items have the same destination name. Select one and press F2 to rename it.';return}
        if(($item.Text.Length - [regex]::Matches($item.Text, '[\uD800-\uDBFF][\uDC00-\uDFFF]').Count) -gt $NameLimit -or $item.Text -in @('.','..') -or $item.Text.IndexOfAny([char[]]'\/') -ge 0){$status.Text="Destination names must be 1-$NameLimit characters. Select the item and press F2 to rename it.";return}
    }
    $script:queue.Clear()
    foreach($item in $pending){$script:queue.Enqueue(@{Args=(@(Format-Args)+@([string]$item.Tag,('t27:'+$destination.Text.TrimEnd('/')+'/'+$item.Text)));Item=$item})}
    Next-Transfer
}
function Pick-Receive {
    if($script:job -or -not $guestList.SelectedItems.Count){$status.Text='Select guest files or folders first.';return}
    try {$paths=@(Select-Local $true $false 'Choose where to receive files');if($paths.Count){Receive-To $paths[0]}}
    catch{Log $_.Exception.Message;$status.Text='The Windows picker could not open.'}
}
function Receive-To($folder) {
    if($script:job){return};$script:queue.Clear()
    foreach($item in $guestList.SelectedItems){$script:queue.Enqueue(@{Args=(@(Format-Args)+@(('t27:'+$script:guestPath.TrimEnd('/')+'/'+$item.Text),(Join-Path $folder $item.Text)));Item=$null})}
    Next-Transfer
}
function Next-Transfer {
    if($script:queue.Count){$next=$script:queue.Dequeue();Start-Job $next.Args 'transfer' $next.Item}
    else{Busy $false;$status.Text='100% - Transfer complete.';Log $status.Text}
}
function Cancel-Job {
    $script:queue.Clear()
    if($script:job){
        if($script:job.Item){$script:job.Item.SubItems[2].Text='Cancelled'}
        if(-not $script:job.Process.HasExited){$script:job.Process.Kill()}
        $script:job.Process.WaitForExit();$script:job.Process.Dispose();$script:job=$null
    }
    Busy $false;Log 'Cancelled. Completed files remain; incomplete guest files stay unpublished.'
    if(-not $script:closing){Start-Job @('--abort') 'abort'}
}
$guestBox.Add_KeyDown({if($_.KeyCode -eq 'Enter'){$_.SuppressKeyPress=$true;Refresh-Guest}})
$guestList.Add_DoubleClick({if($guestList.SelectedItems.Count -eq 1 -and $guestList.SelectedItems[0].SubItems[1].Text -eq 'Folder'){$guestBox.Text=$script:guestPath.TrimEnd('/')+'/'+$guestList.SelectedItems[0].Text;Refresh-Guest}})
$tabs.Add_SelectedIndexChanged({$send.Visible=$tabs.SelectedTab -eq $sendTab;if($tabs.SelectedTab -eq $receiveTab -and -not $guestList.Items.Count -and -not $script:job){Refresh-Guest}})
$timer=New-Object Windows.Forms.Timer;$timer.Interval=80
$timer.Add_Tick({
    if(-not $script:job){return};$j=$script:job
    # Keep a busy worker's output from monopolizing the UI message pump.
    $drained=0
    while($j.Output -and $j.Output.IsCompleted -and $drained -lt 32){
        $line=$j.Output.Result;if($null -eq $line){$j.Output=$null;break}
        if($j.Kind -eq 'list'){$j.Lines.Add($line)}else{Log $line;$status.Text=$line}
        $j.Output=$j.Process.StandardOutput.ReadLineAsync();$drained++
    }
    if($j.Process.HasExited -and -not $j.Output -and $j.Error.IsCompleted){
        $code=$j.Process.ExitCode;$errorText=$j.Error.Result
        if($code -eq 0 -and $j.Kind -eq 'list'){
            $guestList.BeginUpdate();$guestList.Items.Clear()
            foreach($line in $j.Lines){$item=New-Object Windows.Forms.ListViewItem($line.TrimEnd('/'));[void]$item.SubItems.Add($(if($line.EndsWith('/')){'Folder'}else{'File'}));[void]$guestList.Items.Add($item)}
            $guestList.EndUpdate();$status.Text='Select guest items, then Receive selected.'
        }elseif($code -ne 0 -and $j.Item -and $errorText.StartsWith('t27-copy: Destination file already exists: ')){
            $j.Process.Dispose()
            $script:job=$null
            $choice=Resolve-Conflict $j.Item $j.Args[-1]
            if($choice -eq 'Replace'){
                Start-Job (@('--replace')+$j.Args) 'transfer' $j.Item
            }else{
                $script:queue.Clear()
                $j.Item.SubItems[2].Text='Ready'
                Busy $false
                if($choice -eq 'Rename'){Send-Package}
                else{$status.Text='Send cancelled. Existing file kept.'}
            }
            return
        }elseif($code -ne 0){
            $script:queue.Clear();if($j.Item){$j.Item.SubItems[2].Text='Failed'};Log $errorText;$status.Text='Transfer failed. See details below; your package is kept.'
        }elseif($j.Kind -eq 'abort'){$status.Text='Cancelled. Unsent items remain in your package.'}
        elseif($j.Item){$j.Item.SubItems[2].Text='Sent'}
        $kind=$j.Kind;$j.Process.Dispose();$script:job=$null;Busy $false
        if($kind -eq 'transfer' -and $code -eq 0){Next-Transfer}
    }
})
$form.Add_FormClosing({$script:closing=$true;if($script:job){Cancel-Job};$timer.Stop()})
$timer.Start()
[void]$form.ShowDialog()
$timer.Dispose();$form.Dispose()

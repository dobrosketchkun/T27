param([ValidateSet('files','folders','destination')][string]$Kind='files')
$ErrorActionPreference='Stop'
$source=Get-Content -LiteralPath (Join-Path $PSScriptRoot '../../hw/copy/gui.ps1') -Raw -Encoding UTF8
$start=$source.IndexOf("Add-Type -ReferencedAssemblies System.Windows.Forms -TypeDefinition @'")
$end=$source.IndexOf("`n'@",$start)+3
Invoke-Expression $source.Substring($start,$end-$start)
Add-Type -TypeDefinition 'using System; using System.Runtime.InteropServices; public static class PickerTestErrors { [DllImport("kernel32.dll")] public static extern uint SetErrorMode(uint flags); }'
[void][PickerTestErrors]::SetErrorMode(3)
$paths=[TransferPicker]::Select([IntPtr]::Zero,($Kind -ne 'files'),($Kind -ne 'destination'),"T27 picker test $PID")
ConvertTo-Json -InputObject @($paths) -Compress

# setup

Run the commands below in PowerShell from the repository root.

## sudo
[Reference](https://learn.microsoft.com/windows/advanced-settings/sudo/)

Sudo for Windows ships with Windows 11 24H2 and later.

Enable it in inline mode. The elevated process then runs in the current terminal, so a TUI such as btop4win keeps its keyboard input. The other modes do not work for a TUI:
- `forceNewWindow` (the default) opens a new console window.
- `disableInput` blocks keyboard input.

Inline mode is the least secure mode. Read the [security considerations](https://learn.microsoft.com/windows/advanced-settings/sudo/#sudo-security-considerations) before enabling it.

1. Settings > System > Advanced (For developers on older builds) > Enable sudo
1. Set "Configure how sudo runs applications" to "Inline"

Or run this from an elevated terminal:
```powershell
sudo config --enable normal
```

Check the mode:
```powershell
sudo config
```

## btop4win
[Reference](https://github.com/aristocratos/btop4win)

The LHM build uses Libre Hardware Monitor to show GPU stats, CPU temperatures and accurate CPU clocks. It needs admin rights, hence sudo.

### install
Install the MSVC runtime:
```powershell
winget install Microsoft.VCRedist.2015+.x64
```

Download the LHM build to `~\bin\btop4win`:
```powershell
$zip = "$env:TEMP\btop4win-LHM-x64.zip"
Invoke-WebRequest https://github.com/aristocratos/btop4win/releases/latest/download/btop4win-LHM-x64.zip -OutFile $zip
New-Item -ItemType Directory -Force "$HOME\bin" | Out-Null
Expand-Archive $zip -DestinationPath "$HOME\bin" -Force
Remove-Item $zip
```

### conf
btop4win reads `btop.conf` from its own folder. The archive ships a default one, so copy the conf after extracting:
```powershell
Copy-Item windows\btop4win\btop.conf "$HOME\bin\btop4win\btop.conf"
```

The conf differs from the [linux one](../linux/.config/btop/btop.conf) in these settings:
- `enable_ohmr` and `show_gpu` are enabled for LHM.
- `cpu_wide` is enabled.

### run
```powershell
sudo ~\bin\btop4win\btop4win.exe
```

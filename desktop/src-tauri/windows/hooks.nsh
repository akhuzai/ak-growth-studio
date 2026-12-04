; NSIS installer hooks: desktop shortcut, private-network firewall rule, clean uninstall.
!macro NSIS_HOOK_POSTINSTALL
  CreateShortcut "$DESKTOP\AK Growth Studio.lnk" "$INSTDIR\ak-growth-studio.exe"
  ; Allow phones on the PRIVATE (home) network only - never public networks.
  nsExec::Exec 'netsh advfirewall firewall add rule name="AK Growth Studio" dir=in action=allow program="$INSTDIR\akgs-server.exe" profile=private enable=yes'
!macroend

!macro NSIS_HOOK_PREUNINSTALL
  ; stop only this copy's service, not a second copy installed elsewhere
  nsExec::Exec `powershell -NoProfile -Command "Get-Process akgs-server -ErrorAction SilentlyContinue | Where-Object { $$_.Path -like '$INSTDIR*' } | Stop-Process -Force"`
  nsExec::Exec 'schtasks /Delete /F /TN AKGrowthStudio'
  nsExec::Exec 'netsh advfirewall firewall delete rule name="AK Growth Studio"'
  Delete "$DESKTOP\AK Growth Studio.lnk"
  ; Your data folder (%LOCALAPPDATA%\AKGrowthStudio) is kept so a reinstall keeps your history.
  ; Delete it manually (or use Backup > Delete data) if you want a full wipe.
!macroend

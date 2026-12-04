; NSIS hooks for the second copy ("Growth Studio 2", another Instagram account). Own shortcut, firewall rule and
; autostart task, and on uninstall it stops only its own service (the main AK Growth Studio keeps running).
!macro NSIS_HOOK_POSTINSTALL
  CreateShortcut "$DESKTOP\Growth Studio 2.lnk" "$INSTDIR\ak-growth-studio.exe"
  nsExec::Exec 'netsh advfirewall firewall add rule name="Growth Studio 2" dir=in action=allow program="$INSTDIR\akgs-server.exe" profile=private enable=yes'
!macroend

!macro NSIS_HOOK_PREUNINSTALL
  nsExec::Exec `powershell -NoProfile -Command "Get-Process akgs-server -ErrorAction SilentlyContinue | Where-Object { $$_.Path -like '$INSTDIR*' } | Stop-Process -Force"`
  nsExec::Exec 'schtasks /Delete /F /TN AKGrowthStudio2'
  nsExec::Exec 'netsh advfirewall firewall delete rule name="Growth Studio 2"'
  Delete "$DESKTOP\Growth Studio 2.lnk"
  ; Data (%LOCALAPPDATA%\AKGrowthStudio2) is kept so a reinstall keeps the history.
!macroend

; AK Growth Studio - Windows x64 installer (NSIS / Modern UI 2)
; Build:  makensis -DSTAGE=<staging dir> -DOUTFILE=<setup.exe> desktop/windows/installer.nsi
; Staging dir layout:  AK Growth Studio.exe, WebView2Loader.dll (if needed), runtime\python\..., runtime\ffmpeg\...
Unicode true
ManifestDPIAware true
SetCompressor /SOLID lzma
!include "MUI2.nsh"
!include "x64.nsh"
!include "LogicLib.nsh"

!define APP "AK Growth Studio"
!define VER "2.0.0"
!define EXE "AK Growth Studio.exe"
!define REGUN "Software\Microsoft\Windows\CurrentVersion\Uninstall\AKGrowthStudio"
!define RUNKEY "Software\Microsoft\Windows\CurrentVersion\Run"

Name "${APP} ${VER}"
OutFile "${OUTFILE}"
InstallDir "$PROGRAMFILES64\${APP}"
InstallDirRegKey HKLM "${REGUN}" "InstallLocation"
RequestExecutionLevel admin
BrandingText "${APP} ${VER}"
VIProductVersion "2.0.0.0"
VIAddVersionKey "ProductName" "${APP}"
VIAddVersionKey "FileVersion" "${VER}"
VIAddVersionKey "FileDescription" "${APP} installer"
VIAddVersionKey "LegalCopyright" "AK Growth Studio"

!define MUI_ICON "${STAGE}\app.ico"
!define MUI_UNICON "${STAGE}\app.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "Welcome to ${APP}"
!define MUI_WELCOMEPAGE_TEXT "This installs ${APP} ${VER}: your private Instagram growth studio for @Akhuzai.$\r$\n$\r$\nEverything runs on this computer (Python, FFmpeg and the dashboard are included). Nothing else needs to be installed.$\r$\n$\r$\nYour Instagram Direct Messages are never accessed."
!define MUI_FINISHPAGE_RUN "$INSTDIR\${EXE}"
!define MUI_FINISHPAGE_RUN_TEXT "Start ${APP} now (opens the setup wizard)"
!define MUI_COMPONENTSPAGE_SMALLDESC

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "${STAGE}\LICENSE.txt"
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "${APP} requires 64-bit Windows 10 or 11."
    Abort
  ${EndIf}
  SetRegView 64
FunctionEnd

Section "!${APP} (required)" SecMain
  SectionIn RO
  ; stop a running copy before overwriting
  nsExec::Exec 'taskkill /F /IM "${EXE}"'
  nsExec::Exec 'powershell -NoProfile -Command "Get-Process | Where-Object { $$_.Path -like \"$INSTDIR\*\" } | Stop-Process -Force"'
  SetOutPath "$INSTDIR"
  File /r "${STAGE}\*.*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  ; Start menu
  CreateDirectory "$SMPROGRAMS\${APP}"
  CreateShortcut "$SMPROGRAMS\${APP}\${APP}.lnk" "$INSTDIR\${EXE}" "" "$INSTDIR\app.ico"
  CreateShortcut "$SMPROGRAMS\${APP}\Uninstall ${APP}.lnk" "$INSTDIR\Uninstall.exe"
  ; Phones on your PRIVATE home network may reach the dashboard (never public networks)
  nsExec::Exec 'netsh advfirewall firewall delete rule name="${APP}"'
  nsExec::Exec 'netsh advfirewall firewall add rule name="${APP}" dir=in action=allow program="$INSTDIR\runtime\python\pythonw.exe" profile=private enable=yes'
  ; Add/Remove Programs entry
  WriteRegStr HKLM "${REGUN}" "DisplayName" "${APP}"
  WriteRegStr HKLM "${REGUN}" "DisplayVersion" "${VER}"
  WriteRegStr HKLM "${REGUN}" "Publisher" "AK Growth Studio"
  WriteRegStr HKLM "${REGUN}" "DisplayIcon" "$INSTDIR\app.ico"
  WriteRegStr HKLM "${REGUN}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKLM "${REGUN}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKLM "${REGUN}" "NoModify" 1
  WriteRegDWORD HKLM "${REGUN}" "NoRepair" 1
SectionEnd

Section "Desktop shortcut" SecDesktop
  CreateShortcut "$DESKTOP\${APP}.lnk" "$INSTDIR\${EXE}" "" "$INSTDIR\app.ico"
SectionEnd

Section "Start automatically when I sign in (background agents)" SecAutostart
  WriteRegStr HKCU "${RUNKEY}" "${APP}" '"$INSTDIR\${EXE}" --background'
SectionEnd

!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${SecMain} "Application, bundled Python runtime, FFmpeg and dashboard."
  !insertmacro MUI_DESCRIPTION_TEXT ${SecDesktop} "Adds a shortcut on the desktop."
  !insertmacro MUI_DESCRIPTION_TEXT ${SecAutostart} "Starts in the system tray at sign-in so comment monitoring and analysis keep running. Can be changed later from the tray menu."
!insertmacro MUI_FUNCTION_DESCRIPTION_END

Section "Uninstall"
  SetRegView 64
  nsExec::Exec 'taskkill /F /IM "${EXE}"'
  nsExec::Exec 'powershell -NoProfile -Command "Get-Process | Where-Object { $$_.Path -like \"$INSTDIR\*\" } | Stop-Process -Force"'
  Sleep 1000
  DeleteRegValue HKCU "${RUNKEY}" "${APP}"
  nsExec::Exec 'schtasks /Delete /F /TN AKGrowthStudio'
  nsExec::Exec 'netsh advfirewall firewall delete rule name="${APP}"'
  Delete "$DESKTOP\${APP}.lnk"
  RMDir /r "$SMPROGRAMS\${APP}"
  RMDir /r "$INSTDIR\runtime"
  Delete "$INSTDIR\${EXE}"
  Delete "$INSTDIR\*.dll"
  Delete "$INSTDIR\app.ico"
  Delete "$INSTDIR\LICENSE.txt"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  DeleteRegKey HKLM "${REGUN}"
  MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 "Also delete your data (database, analysis, backups) in $LOCALAPPDATA\AKGrowthStudio?$\r$\n$\r$\nChoose No to keep it for a future reinstall." IDNO keep
    RMDir /r "$LOCALAPPDATA\AKGrowthStudio"
  keep:
SectionEnd

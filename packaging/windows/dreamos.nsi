; DreamOS Windows installer (per-user, no admin needed). Build: makensis -DVERSION=1.0.0 dreamos.nsi
Unicode true
!include "MUI2.nsh"
!ifndef VERSION
  !define VERSION "1.0.0"
!endif
!define APP "DreamOS"
!define UNKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\DreamOS"

Name "${APP} ${VERSION}"
OutFile "..\..\dist\DreamOS-Setup-${VERSION}.exe"
InstallDir "$LOCALAPPDATA\DreamOS"
InstallDirRegKey HKCU "Software\DreamOS" "InstallDir"
RequestExecutionLevel user
SetCompressor /SOLID lzma
BrandingText "DreamOS ${VERSION} - DreamLance IT (Noman)"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "DreamOS"
VIAddVersionKey "CompanyName" "DreamLance IT"
VIAddVersionKey "FileDescription" "DreamOS personal AI operations system"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "DreamLance IT"

!define MUI_ICON "dreamos.ico"
!define MUI_UNICON "dreamos.ico"
!define MUI_WELCOMEPAGE_TITLE "DreamOS install"
!define MUI_WELCOMEPAGE_TEXT "DreamOS tomar PC te ekta app hishebe install hobe (admin lagbe na).$\r$\n$\r$\nInstaller DreamOS-er nijer Python (~11 MB) ar dorkari package namabe - internet lagbe, 5-15 minute lagte pare. Alada kore Python install korte hobe na.$\r$\n$\r$\nDreamOS nijer window-e khulbe, ghorir pashe tray icon thakbe. Tomar data (settings, key, history) ei PC tei thakbe."
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "DreamOS ekhoni kholo"
!define MUI_FINISHPAGE_RUN_FUNCTION LaunchNow
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Function LaunchNow
  Exec '"$WINDIR\System32\wscript.exe" "$INSTDIR\DreamOS.vbs"'
FunctionEnd

Section "DreamOS (dorkari)" SecMain
  SectionIn RO
  IfFileExists "$INSTDIR\stop.vbs" 0 +2
    ExecWait '"$WINDIR\System32\wscript.exe" "$INSTDIR\stop.vbs" /quiet /all'
  SetOutPath "$INSTDIR"
  RMDir /r "$INSTDIR\app"
  File /r "payload\*.*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "Software\DreamOS" "InstallDir" "$INSTDIR"

  DetailPrint "Python ar package install hochhe - kalo window ta bondho korona..."
  ExecWait 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$INSTDIR\install.ps1" -Dir "$INSTDIR"' $0
  StrCmp $0 "0" setup_ok
    MessageBox MB_ICONEXCLAMATION "Setup shesh hoyni (code $0).$\r$\nLog: $INSTDIR\install.log$\r$\nInternet check kore installer abar chalao."
  setup_ok:

  CreateDirectory "$SMPROGRAMS\DreamOS"
  CreateShortcut "$SMPROGRAMS\DreamOS\DreamOS.lnk" "$WINDIR\System32\wscript.exe" '"$INSTDIR\DreamOS.vbs"' "$INSTDIR\dreamos.ico"
  CreateShortcut "$SMPROGRAMS\DreamOS\Stop DreamOS.lnk" "$WINDIR\System32\wscript.exe" '"$INSTDIR\stop.vbs" /all' "$INSTDIR\dreamos.ico"
  CreateShortcut "$SMPROGRAMS\DreamOS\Settings file (dreamos.env).lnk" "notepad.exe" '"$INSTDIR\dreamos.env"'
  CreateShortcut "$SMPROGRAMS\DreamOS\Uninstall DreamOS.lnk" "$INSTDIR\Uninstall.exe"
  CreateShortcut "$DESKTOP\DreamOS.lnk" "$WINDIR\System32\wscript.exe" '"$INSTDIR\DreamOS.vbs"' "$INSTDIR\dreamos.ico"

  WriteRegStr HKCU "${UNKEY}" "DisplayName" "DreamOS"
  WriteRegStr HKCU "${UNKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNKEY}" "Publisher" "DreamLance IT (Noman)"
  WriteRegStr HKCU "${UNKEY}" "DisplayIcon" "$INSTDIR\dreamos.ico"
  WriteRegStr HKCU "${UNKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${UNKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNKEY}" "NoRepair" 1
SectionEnd

Section "Windows chalu hole DreamOS o chalu" SecAuto
  CreateShortcut "$SMSTARTUP\DreamOS (server).lnk" "$WINDIR\System32\wscript.exe" '"$INSTDIR\DreamOS.vbs" /server' "$INSTDIR\dreamos.ico"
SectionEnd

Section "Uninstall"
  IfFileExists "$INSTDIR\stop.vbs" 0 +2
    ExecWait '"$WINDIR\System32\wscript.exe" "$INSTDIR\stop.vbs" /quiet /all'
  Delete "$DESKTOP\DreamOS.lnk"
  Delete "$SMSTARTUP\DreamOS (server).lnk"
  RMDir /r "$SMPROGRAMS\DreamOS"
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\.venv"
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\tests"
  MessageBox MB_YESNO|MB_ICONQUESTION "Tomar DreamOS data (settings, encrypted key, chat history, lessons) o muchhe dibo?$\r$\n'No' dile data thakbe, pore abar install korle fire pabe." IDNO keep_data
    RMDir /r "$INSTDIR\data"
  keep_data:
  Delete "$INSTDIR\*.*"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${UNKEY}"
  DeleteRegKey HKCU "Software\DreamOS"
SectionEnd

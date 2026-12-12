Unicode true
RequestExecutionLevel user
!include "x64.nsh"
!include "LogicLib.nsh"
Name "FreeTec Monitor"
OutFile "${OUTPUT}"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "FreeTec Monitor"
VIAddVersionKey "FileDescription" "FreeTec Monitor Setup"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "EpicNori"
SetCompressor /SOLID lzma
SetDateSave off
ShowInstDetails show
Page instfiles
UninstPage uninstConfirm
UninstPage instfiles

!ifdef SANDBOX
  !define ROOT "${SANDBOX}\FreeTec Monitor"
  !define DESK "${SANDBOX}\Desktop"
  !define MENU "${SANDBOX}\Programs"
  !define KEY "Software\FreeTecInstallerTests\${TESTID}"
!else
  !define ROOT "$LOCALAPPDATA\Programs\FreeTec Monitor"
  !define DESK "$DESKTOP"
  !define MENU "$SMPROGRAMS"
  !define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\EpicNori.FreeTecMonitor"
!endif

!macro Initialize prefix
Function ${prefix}.onInit
  SetShellVarContext current
  StrCpy $INSTDIR "${ROOT}"
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "FreeTec Monitor requires 64-bit Windows." /SD IDOK
    Abort
  ${EndIf}
  SetRegView 64
  System::Call 'kernel32::OpenEventW(i 0x100000, i 0, w "Local\FreeTecMonitor.Activate.v1") p.r0'
  ${If} $0 != 0
    System::Call 'kernel32::CloseHandle(p r0)'
    MessageBox MB_ICONSTOP "Close the FreeTec Monitor window before continuing." /SD IDOK
    Abort
  ${EndIf}
FunctionEnd
!macroend
!insertmacro Initialize ""
!insertmacro Initialize "un"

!macro Link folder id
  ; A source-checkout shortcut may predate the first standalone installation.
  ${If} ${FileExists} "${folder}\FreeTec Monitor.lnk"
  ${AndIfNot} ${FileExists} "$INSTDIR\Uninstall.exe"
    System::Call 'kernel32::CopyFileW(w "${folder}\FreeTec Monitor.lnk", w "$INSTDIR\previous-${id}.lnk", i 1) i.r0'
    ${If} $0 = 0
      Abort "Could not preserve the previous ${id} shortcut."
    ${EndIf}
  ${EndIf}
  CreateShortcut "${folder}\FreeTec Monitor.lnk" "$INSTDIR\runtime\pythonw.exe" "-E -S -B -m filament_monitor.desktop" "$SYSDIR\perfmon.exe" 0 SW_SHOWNORMAL "" "FreeTec Monitor | USB temperature and humidity"
  IfErrors 0 +2
    Abort "Cannot create the ${id} shortcut."
  GetFileTime "${folder}\FreeTec Monitor.lnk" $0 $1
  WriteRegStr HKCU "${KEY}" "${id}Time" "$0:$1"
!macroend

!macro Unlink folder id
  ; Leave a link replaced by the user (and any original backup) alone.
  ReadRegStr $2 HKCU "${KEY}" "${id}Time"
  GetFileTime "${folder}\FreeTec Monitor.lnk" $0 $1
  ${If} "$0:$1" == "$2"
    Delete "${folder}\FreeTec Monitor.lnk"
    ${If} ${FileExists} "$INSTDIR\previous-${id}.lnk"
      System::Call 'kernel32::CopyFileW(w "$INSTDIR\previous-${id}.lnk", w "${folder}\FreeTec Monitor.lnk", i 1) i.r0'
      ${If} $0 != 0
        Delete "$INSTDIR\previous-${id}.lnk"
      ${EndIf}
    ${EndIf}
  ${EndIf}
!macroend

Section
  SetOutPath "$INSTDIR"
  File /r "${STAGE}\*"
  ClearErrors
  !insertmacro Link "${DESK}" "Desktop"
  !insertmacro Link "${MENU}" "Programs"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "${KEY}" "DisplayName" "FreeTec Monitor"
  WriteRegStr HKCU "${KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${KEY}" "Publisher" "EpicNori"
  WriteRegStr HKCU "${KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${KEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKCU "${KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${KEY}" "NoRepair" 1
  IfErrors 0 +2
    Abort "Cannot register FreeTec Monitor."
SectionEnd

Section "Uninstall"
  !insertmacro Unlink "${DESK}" "Desktop"
  !insertmacro Unlink "${MENU}" "Programs"
  !include "${STAGE}\..\remove.nsh"
  RMDir "$INSTDIR\filament_monitor\__pycache__"
  RMDir "$INSTDIR\filament_monitor"
  RMDir "$INSTDIR\web"
  RMDir "$INSTDIR\runtime"
  Delete "$INSTDIR\Uninstall.exe"
  DeleteRegKey HKCU "${KEY}"
!ifdef SANDBOX
  DeleteRegKey /ifempty HKCU "Software\FreeTecInstallerTests"
!endif
  RMDir "$INSTDIR"
SectionEnd

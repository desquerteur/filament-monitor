Unicode true
RequestExecutionLevel user
LoadLanguageFile "${NSISDIR}\Contrib\Language files\German.nlf"
!include "x64.nsh"
!include "LogicLib.nsh"
Name "Temperatursensor"
Icon "${STAGE}\web\thermometer-red.ico"
UninstallIcon "${STAGE}\web\thermometer-red.ico"
OutFile "${OUTPUT}"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "Temperatursensor"
VIAddVersionKey "FileDescription" "Temperatursensor – Installation"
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
    MessageBox MB_ICONSTOP "Temperatursensor benötigt Windows (64 Bit)." /SD IDOK
    Abort
  ${EndIf}
  SetRegView 64
!ifdef SANDBOX
  System::Call 'kernel32::OpenEventW(i 0x100000, i 0, w "Local\${TESTID}") p.r0'
!else
  ; Hold the setup marker for this process's lifetime. Do not replace a runtime
  ; while another launch is still importing its first modules.
  System::Call 'kernel32::CreateEventW(p 0, i 1, i 0, w "Local\Temperatursensor.Setup.v1") p.r1'
  ${If} $1 == 0
    Abort
  ${EndIf}
  System::Call 'kernel32::OpenEventW(i 0x100000, i 0, w "Local\Temperatursensor.Starting.v1") p.r0'
  ${If} $0 != 0
    System::Call 'kernel32::CloseHandle(p r0)'
    MessageBox MB_ICONSTOP "Temperatursensor wird gestartet. Bitte das Fenster vor der Installation schließen." /SD IDOK
    Abort
  ${EndIf}
  System::Call 'kernel32::OpenEventW(i 0x100000, i 0, w "Local\FreeTecMonitor.Activate.v1") p.r0'
!endif
  ${If} $0 != 0
    System::Call 'kernel32::CloseHandle(p r0)'
    MessageBox MB_ICONSTOP "Bitte vor dem Fortfahren das Temperatursensor-Fenster schließen." /SD IDOK
    Abort
  ${EndIf}
FunctionEnd
!macroend
!insertmacro Initialize ""
!insertmacro Initialize "un"

!macro Link folder id
  ; Identify only an installer-owned pre-rename link, before replacing its timestamp.
  StrCpy $3 "keep"
  ReadRegStr $2 HKCU "${KEY}" "${id}Time"
  ${If} ${FileExists} "${folder}\FreeTec Monitor.lnk"
    GetFileTime "${folder}\FreeTec Monitor.lnk" $0 $1
    ${If} "$0:$1" == "$2"
      StrCpy $3 "remove"
    ${EndIf}
  ${EndIf}
  ClearErrors
  ; A source-checkout shortcut may predate the first standalone installation.
  ${If} ${FileExists} "${folder}\Temperatursensor.lnk"
  ${AndIfNot} ${FileExists} "$INSTDIR\Uninstall.exe"
    System::Call 'kernel32::CopyFileW(w "${folder}\Temperatursensor.lnk", w "$INSTDIR\previous-Temperatursensor-${id}.lnk", i 1) i.r0'
    ${If} $0 = 0
      Abort "Die bisherige Verknüpfung konnte nicht gesichert werden."
    ${EndIf}
  ${EndIf}
  CreateShortcut "${folder}\Temperatursensor.lnk" "$INSTDIR\Temperatursensor.exe" "" "$INSTDIR\web\thermometer-red.ico" 0 SW_SHOWNORMAL "" "Temperatursensor | Temperatur und Luftfeuchtigkeit über USB"
  IfErrors 0 +2
    Abort "Verknüpfung konnte nicht erstellt werden."
  GetFileTime "${folder}\Temperatursensor.lnk" $0 $1
  ${If} $3 == "remove"
    Delete "${folder}\FreeTec Monitor.lnk"
    IfErrors 0 +2
      Abort "Alte Verknüpfung konnte nicht entfernt werden."
  ${EndIf}
  WriteRegStr HKCU "${KEY}" "${id}Time" "$0:$1"
!macroend

!macro Unlink folder id
  ; Leave a link replaced by the user (and any original backup) alone.
  ReadRegStr $2 HKCU "${KEY}" "${id}Time"
  GetFileTime "${folder}\Temperatursensor.lnk" $0 $1
  ${If} "$0:$1" == "$2"
    Delete "${folder}\Temperatursensor.lnk"
    ${If} ${FileExists} "$INSTDIR\previous-Temperatursensor-${id}.lnk"
      System::Call 'kernel32::CopyFileW(w "$INSTDIR\previous-Temperatursensor-${id}.lnk", w "${folder}\Temperatursensor.lnk", i 1) i.r0'
      ${If} $0 != 0
        Delete "$INSTDIR\previous-Temperatursensor-${id}.lnk"
      ${EndIf}
    ${EndIf}
  ${EndIf}
!macroend

Section
  ; Check both destinations before writing any upgrade files.
  ReadRegStr $0 HKCU "${KEY}" "DisplayName"
  ${If} $0 == "FreeTec Monitor"
    ${If} ${FileExists} "${DESK}\Temperatursensor.lnk"
    ${OrIf} ${FileExists} "${MENU}\Temperatursensor.lnk"
      Abort "Es gibt bereits eine andere Verknüpfung namens Temperatursensor."
    ${EndIf}
  ${EndIf}
  SetOutPath "$INSTDIR"
  File /r /x Temperatursensor.exe "${STAGE}\*"
  ; A launch during setup may still be displaying the "updating" message.
  SetOverwrite try
  File "${STAGE}\Temperatursensor.exe"
  SetOverwrite on
  ${IfNot} ${FileExists} "$INSTDIR\Temperatursensor.exe"
    Abort "Temperatursensor.exe konnte nicht installiert werden."
  ${EndIf}
  ClearErrors
  !insertmacro Link "${DESK}" "Desktop"
  !insertmacro Link "${MENU}" "Programs"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "${KEY}" "DisplayIcon" "$INSTDIR\web\thermometer-red.ico"
  WriteRegStr HKCU "${KEY}" "DisplayName" "Temperatursensor"
  ; Upgrades from legacy clients have no request receipt.
  ReadRegStr $4 HKCU "${KEY}" "DisplayVersion"
  ${If} $4 != ""
  ${AndIf} $4 != "${VERSION}"
    FileOpen $5 "$INSTDIR\UPGRADED" w
    FileWrite $5 "${VERSION}"
    FileClose $5
  ${EndIf}
  ClearErrors
  WriteRegStr HKCU "${KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${KEY}" "Publisher" "EpicNori"
  WriteRegStr HKCU "${KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${KEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKCU "${KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${KEY}" "NoRepair" 1
  IfErrors 0 +2
    Abort "Temperatursensor konnte nicht registriert werden."
SectionEnd

Section "Uninstall"
  !insertmacro Unlink "${DESK}" "Desktop"
  !insertmacro Unlink "${MENU}" "Programs"
  !include "${STAGE}\..\remove.nsh"
  RMDir "$INSTDIR\filament_monitor\__pycache__"
  RMDir "$INSTDIR\filament_monitor"
  RMDir "$INSTDIR\web"
  RMDir "$INSTDIR\runtime"
  Delete "$INSTDIR\UPGRADED"
  Delete "$INSTDIR\Uninstall.exe"
  DeleteRegKey HKCU "${KEY}"
!ifdef SANDBOX
  DeleteRegKey /ifempty HKCU "Software\FreeTecInstallerTests"
!endif
  RMDir "$INSTDIR"
SectionEnd

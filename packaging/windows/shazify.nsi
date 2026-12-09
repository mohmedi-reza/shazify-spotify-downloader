; Shazify Windows installer (NSIS)
; Build (CI):
;   makensis /DVERSION=2.12.0 /DSOURCE_DIR=dist /DICON=app.ico /DOUTFILE=out\Shazify-Setup.exe packaging\windows\shazify.nsi

!ifndef VERSION
  !define VERSION "0.0.0"
!endif
!ifndef SOURCE_DIR
  !define SOURCE_DIR "..\..\dist"
!endif
!ifndef OUTFILE
  !define OUTFILE "Shazify-Setup.exe"
!endif
!ifndef ICON
  !define ICON "..\..\app.ico"
!endif

Unicode true
RequestExecutionLevel admin
SetCompressor /SOLID lzma

Name "Shazify"
BrandingText "Shazify by Reza Mohmedi"
OutFile "${OUTFILE}"
InstallDir "$PROGRAMFILES64\Shazify"
InstallDirRegKey HKLM "Software\Shazify" "InstallDir"
ShowInstDetails show
ShowUninstDetails show

!include "MUI2.nsh"
!include "FileFunc.nsh"

!define MUI_ABORTWARNING
!define MUI_ICON "${ICON}"
!define MUI_UNICON "${ICON}"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "English"

VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "Shazify"
VIAddVersionKey "CompanyName" "Reza Mohmedi"
VIAddVersionKey "LegalCopyright" "Copyright (C) 2026 Reza Mohmedi"
VIAddVersionKey "FileDescription" "Shazify Setup"
VIAddVersionKey "FileVersion" "${VERSION}.0"
VIAddVersionKey "ProductVersion" "${VERSION}.0"

Section "Install" SecInstall
  SetOutPath "$INSTDIR"
  File "${SOURCE_DIR}\Shazify.exe"
  File /oname=shazify.exe "${SOURCE_DIR}\shazify-cli.exe"

  CreateDirectory "$SMPROGRAMS\Shazify"
  CreateShortCut "$SMPROGRAMS\Shazify\Shazify.lnk" "$INSTDIR\Shazify.exe"
  CreateShortCut "$SMPROGRAMS\Shazify\Uninstall Shazify.lnk" "$INSTDIR\Uninstall.exe"
  CreateShortCut "$DESKTOP\Shazify.lnk" "$INSTDIR\Shazify.exe"

  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKLM "Software\Shazify" "InstallDir" "$INSTDIR"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\Shazify" "DisplayName" "Shazify"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\Shazify" "DisplayVersion" "${VERSION}"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\Shazify" "Publisher" "Reza Mohmedi"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\Shazify" "DisplayIcon" "$INSTDIR\Shazify.exe"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\Shazify" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\Shazify" "InstallLocation" "$INSTDIR"
  WriteRegDWORD HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\Shazify" "NoModify" 1
  WriteRegDWORD HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\Shazify" "NoRepair" 1
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  IntFmt $0 "0x%08X" $0
  WriteRegDWORD HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\Shazify" "EstimatedSize" "$0"
SectionEnd

Section "Uninstall"
  Delete "$INSTDIR\Shazify.exe"
  Delete "$INSTDIR\shazify.exe"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"

  Delete "$SMPROGRAMS\Shazify\Shazify.lnk"
  Delete "$SMPROGRAMS\Shazify\Uninstall Shazify.lnk"
  RMDir "$SMPROGRAMS\Shazify"
  Delete "$DESKTOP\Shazify.lnk"

  DeleteRegKey HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\Shazify"
  DeleteRegKey HKLM "Software\Shazify"
SectionEnd

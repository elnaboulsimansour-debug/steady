; =====================================================================================================
;  STEADY 5 - Setup
;
;  One Steady-Setup.exe that carries everything Steady needs - Setup itself downloads nothing:
;    1. the app (code, fonts, sample files)
;    2. a private Python 3.12 (python-build-standalone; touches nothing else on the PC)
;    3. every package (Qt, OpenCV, NumPy, SciPy, ONNX Runtime + DirectML, FFmpeg, faster-whisper)
;    4. the AI models (Segment Anything for click-to-select / remove, LaMa for the fill, Real-ESRGAN)
;  then makes shortcuts, an uninstaller and an Apps & Features entry. Per-user install: no admin prompt.
;  The payload is built by installer/build_payload.sh; pass its folder with -DPAYLOAD=<dir>/payload.
;  Running Setup again over an existing install repairs/updates it and reuses what is already there.
;
;  Every page is drawn from scratch (no stock wizard): dark window, dark title bar, Steady's artwork,
;  a live install log, step lights and a progress bar.
;
;  Build:  makensis installer/Steady.nsi        (Linux or Windows; output: dist/Steady-Setup.exe)
; =====================================================================================================
Unicode true
Target amd64-unicode
ManifestDPIAware true
ManifestSupportedOS Win10
SetCompressor /SOLID lzma
SetCompressorDictSize 64

!define APP        "Steady"
!define VERSION    "1.0.0-beta.1"
!define VLABEL     "Beta 1.0"
!define VNUM       "1.0.0.2001"
!define PUBLISHER  "Steady"
!define UNINST_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\Steady"
!define SRC        ".."
!ifndef PAYLOAD
  !define PAYLOAD  "build\payload"
!endif

Name "${APP}"
Caption "Steady Setup"
UninstallCaption "Uninstall Steady"
OutFile "${SRC}\dist\Steady-Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\Steady"
InstallDirRegKey HKCU "${UNINST_KEY}" "InstallLocation"
RequestExecutionLevel user
Icon "${SRC}\assets\steady.ico"
UninstallIcon "${SRC}\assets\steady.ico"
BrandingText " "
ShowInstDetails show
ShowUninstDetails show
XPStyle on
AutoCloseWindow true          ; the finish page opens by itself when the install ends

VIProductVersion "${VNUM}"
VIAddVersionKey "ProductName" "Steady"
VIAddVersionKey "FileDescription" "Steady Setup"
VIAddVersionKey "FileVersion" "${VNUM}"
VIAddVersionKey "ProductVersion" "${VLABEL}"
VIAddVersionKey "CompanyName" "${PUBLISHER}"
VIAddVersionKey "LegalCopyright" "Steady"

!include LogicLib.nsh
!include nsDialogs.nsh
!include WinMessages.nsh
!include FileFunc.nsh

; ----------------------------------------------------------------------------------------- colours
!define C_BG      0B0C0D
!define C_PANEL   15181B
!define C_TEXT    F4F4F1
!define C_MUTED   9AA1A8
!define C_FAINT   5B626A
!define C_GREEN   3DF07A
!define C_INK     08090A
!define C_RED     FF5C5C
; COLORREF (0x00BBGGRR) versions for the Win32 calls
!define CR_BG     0x000D0C0B
!define CR_PANEL  0x001B1815
!define CR_GREEN  0x007AF03D

; window client size in 96-dpi pixels
!define WIN_W 760
!define WIN_H 560

Var Dpi
Var LaunchExe                ; Steady.exe (its own process: taskbar pins work), or pythonw.exe as a fallback
Var LaunchArgs
Var Page
Var FTitle
Var FBody
Var FMono
Var FMonoB
Var FBtn
Var ImgHero
Var OptDesktop
Var OptStart
Var OptLaunch
Var LblDesktop
Var LblStart
Var LblLaunch
Var LblPath
Var SqDesktop
Var SqStart
Var SqLaunch
Var StepLbl1
Var StepLbl2
Var StepLbl3
Var StepLbl4
Var StepLbl5
Var StatusLbl
Var Bar
Var Busy
Var Failed
Var FailMsg
Var Log
Var CurStep
Var Preview
Var Count
Var BtnGo

; ===================================================================================== helpers
; scale a 96-dpi pixel value to the monitor's DPI
!macro PX OUT V
  IntOp ${OUT} ${V} * $Dpi
  IntOp ${OUT} ${OUT} / 96
!macroend

; create a control at 96-dpi coordinates; result in $R9
!macro CTL CLASS STYLE EXSTYLE X Y W H TEXT
  !insertmacro PX $R1 ${X}
  !insertmacro PX $R2 ${Y}
  !insertmacro PX $R3 ${W}
  !insertmacro PX $R4 ${H}
  nsDialogs::CreateControl ${CLASS} ${STYLE} ${EXSTYLE} $R1 $R2 $R3 $R4 "${TEXT}"
  Pop $R9
!macroend

!define LABEL_STYLE  0x50000100           ; WS_CHILD|WS_VISIBLE|SS_NOTIFY
!define LABEL_CENTER 0x50000301           ; + SS_CENTER + SS_CENTERIMAGE
!define LABEL_VCENTER 0x50000300          ; + SS_CENTERIMAGE (single line, vertically centred)
!define BMP_STYLE    0x5000000E           ; SS_BITMAP

!macro LABEL X Y W H TEXT FONT FG BG
  !insertmacro CTL "STATIC" ${LABEL_STYLE} 0 ${X} ${Y} ${W} ${H} "${TEXT}"
  SendMessage $R9 ${WM_SETFONT} ${FONT} 1
  SetCtlColors $R9 ${FG} ${BG}
!macroend

; a flat button: a centred label with a solid fill
!macro BUTTON X Y W H TEXT FG BG CALLBACK
  !insertmacro CTL "STATIC" ${LABEL_CENTER} 0 ${X} ${Y} ${W} ${H} "${TEXT}"
  SendMessage $R9 ${WM_SETFONT} $FBtn 1
  SetCtlColors $R9 ${FG} ${BG}
  ${NSD_OnClick} $R9 ${CALLBACK}
!macroend

!macro IMAGE X Y W H FILE HANDLE
  !insertmacro CTL "STATIC" ${BMP_STYLE} 0 ${X} ${Y} ${W} ${H} ""
  ${NSD_SetStretchedImage} $R9 "${FILE}" ${HANDLE}
!macroend

!macro HIDE ID
  GetDlgItem $R0 $HWNDPARENT ${ID}
  ${If} $R0 <> 0
    ShowWindow $R0 ${SW_HIDE}
  ${EndIf}
!macroend

!macro FONT OUT FACE PT WEIGHT
  CreateFont ${OUT} "${FACE}" ${PT} ${WEIGHT}
!macroend

; ===================================================================================== window chrome
!macro DarkWindow
  ; Windows 11: dark title bar in exactly the window colour
  System::Call 'dwmapi::DwmSetWindowAttribute(p $HWNDPARENT, i 20, *i 1, i 4)'
  System::Call 'dwmapi::DwmSetWindowAttribute(p $HWNDPARENT, i 35, *i ${CR_BG}, i 4)'
  System::Call 'dwmapi::DwmSetWindowAttribute(p $HWNDPARENT, i 33, *i 2, i 4)'      ; round corners
  SetCtlColors $HWNDPARENT ${C_TEXT} ${C_BG}
!macroend

Function LayoutWindow
  System::Call 'user32::GetDpiForWindow(p $HWNDPARENT)i.r0'
  ${If} $0 < 96
    StrCpy $0 96
  ${EndIf}
  StrCpy $Dpi $0
  ; size the window so its CLIENT area is WIN_W x WIN_H at this DPI
  System::Call '*(i,i,i,i)p.r1'
  System::Call 'user32::GetWindowRect(p $HWNDPARENT, p r1)'
  System::Call '*$1(i.r2,i.r3,i.r4,i.r5)'
  System::Call 'user32::GetClientRect(p $HWNDPARENT, p r1)'
  System::Call '*$1(i,i,i.r6,i.r7)'
  System::Free $1
  IntOp $8 $4 - $2
  IntOp $8 $8 - $6          ; non-client width
  IntOp $9 $5 - $3
  IntOp $9 $9 - $7          ; non-client height
  !insertmacro PX $6 ${WIN_W}
  !insertmacro PX $7 ${WIN_H}
  IntOp $4 $6 + $8
  IntOp $5 $7 + $9
  ; centre on the work area
  System::Call 'user32::GetSystemMetrics(i 0)i.r2'
  System::Call 'user32::GetSystemMetrics(i 1)i.r3'
  IntOp $2 $2 - $4
  IntOp $2 $2 / 2
  IntOp $3 $3 - $5
  IntOp $3 $3 / 2
  System::Call 'user32::SetWindowPos(p $HWNDPARENT, p 0, i r2, i r3, i r4, i r5, i 0x14)'
  ; the page area fills the whole client; every stock control is hidden
  GetDlgItem $0 $HWNDPARENT 1018
  System::Call 'user32::SetWindowPos(p r0, p 0, i 0, i 0, i r6, i r7, i 0x14)'
  Call HideChrome
FunctionEnd

Function HideChrome            ; NSIS re-shows its stock buttons on every page change
  !insertmacro HIDE 1
  !insertmacro HIDE 2
  !insertmacro HIDE 3
  !insertmacro HIDE 1028
  !insertmacro HIDE 1034
  !insertmacro HIDE 1035
  !insertmacro HIDE 1036
  !insertmacro HIDE 1037
  !insertmacro HIDE 1038
  !insertmacro HIDE 1039
  !insertmacro HIDE 1045
  !insertmacro HIDE 1256
FunctionEnd

Function .onInit
  InitPluginsDir
  File "/oname=$PLUGINSDIR\splash.bmp" "art\splash.bmp"
  File "/oname=$PLUGINSDIR\hero.bmp"   "art\hero.bmp"
  File "/oname=$PLUGINSDIR\header.bmp" "art\header.bmp"
  File "/oname=$PLUGINSDIR\finish.bmp" "art\finish.bmp"
  File "/oname=$PLUGINSDIR\SpaceMono-Regular.ttf" "${SRC}\assets\fonts\SpaceMono-Regular.ttf"
  File "/oname=$PLUGINSDIR\SpaceMono-Bold.ttf"    "${SRC}\assets\fonts\SpaceMono-Bold.ttf"
  ; Steady's mono face, for this process only (nothing is installed into Windows\Fonts)
  System::Call 'gdi32::AddFontResourceEx(t "$PLUGINSDIR\SpaceMono-Regular.ttf", i 0x10, p 0)'
  System::Call 'gdi32::AddFontResourceEx(t "$PLUGINSDIR\SpaceMono-Bold.ttf", i 0x10, p 0)'
  StrCpy $OptDesktop 1
  StrCpy $OptStart 1
  StrCpy $OptLaunch 1
  StrCpy $Failed 0
  StrCpy $Preview 0
  ${GetParameters} $0
  ${GetOptions} $0 "/previewfinish" $1
  ${IfNot} ${Errors}
    StrCpy $Preview 1
  ${EndIf}
  ${IfNot} ${Silent}
    advsplash::show 1500 350 300 -1 "$PLUGINSDIR\splash"
    Pop $0
  ${EndIf}
FunctionEnd

Function .onInstSuccess
  ; silent update from inside Steady (Setup.exe /S /RELAUNCH): start the new version when done
  ${If} ${Silent}
    ${GetParameters} $0
    ${GetOptions} $0 "/RELAUNCH" $1
    ${IfNot} ${Errors}
    ${AndIf} $Failed != 1
      Exec '"$LaunchExe" $LaunchArgs'
    ${EndIf}
  ${EndIf}
FunctionEnd

Function .onGUIInit
  Call LayoutWindow
  !insertmacro DarkWindow
  !insertmacro FONT $FTitle "Segoe UI" 22 600
  !insertmacro FONT $FBody  "Segoe UI" 11 400
  !insertmacro FONT $FMono  "Space Mono" 9 400
  !insertmacro FONT $FMonoB "Space Mono" 10 700
  !insertmacro FONT $FBtn   "Space Mono" 11 700
FunctionEnd

; ===================================================================================== pages
Page custom WelcomeShow
Page instfiles InstPre InstShow InstLeave
Page custom FinishShow

; ------------------------------------------------------------------- welcome
Function OptLabel   ; $0 = label hwnd, $1 = on/off, $2 = text, $3 = its indicator square
  SendMessage $0 ${WM_SETTEXT} 0 "STR:$2"
  ${If} $1 == 1
    SetCtlColors $0 ${C_TEXT} ${C_BG}
    SetCtlColors $3 ${C_GREEN} ${C_GREEN}
  ${Else}
    SetCtlColors $0 ${C_FAINT} ${C_BG}
    SetCtlColors $3 2A2F35 2A2F35
  ${EndIf}
  System::Call 'user32::InvalidateRect(p r0, p 0, i 1)'
  System::Call 'user32::InvalidateRect(p r3, p 0, i 1)'
FunctionEnd

Function RefreshOpts
  StrCpy $0 $LblDesktop
  StrCpy $1 $OptDesktop
  StrCpy $2 "Desktop shortcut"
  StrCpy $3 $SqDesktop
  Call OptLabel
  StrCpy $0 $LblStart
  StrCpy $1 $OptStart
  StrCpy $2 "Start menu entry"
  StrCpy $3 $SqStart
  Call OptLabel
  StrCpy $0 $LblLaunch
  StrCpy $1 $OptLaunch
  StrCpy $2 "Open Steady when Setup finishes"
  StrCpy $3 $SqLaunch
  Call OptLabel
FunctionEnd

Function ToggleDesktop
  Call StopCountdown
  IntOp $OptDesktop 1 - $OptDesktop
  Call RefreshOpts
FunctionEnd
Function ToggleStart
  Call StopCountdown
  IntOp $OptStart 1 - $OptStart
  Call RefreshOpts
FunctionEnd
Function ToggleLaunch
  Call StopCountdown
  IntOp $OptLaunch 1 - $OptLaunch
  Call RefreshOpts
FunctionEnd

Function ChangeDir
  Call StopCountdown
  nsDialogs::SelectFolderDialog "Install Steady to" "$INSTDIR"
  Pop $0
  ${If} $0 != error
    StrCpy $INSTDIR "$0\Steady"
    SendMessage $LblPath ${WM_SETTEXT} 0 "STR:$INSTDIR"
  ${EndIf}
FunctionEnd

Function GoNext
  ${NSD_KillTimer} Countdown
  SendMessage $HWNDPARENT ${WM_COMMAND} 1 0
FunctionEnd
Function Countdown
  IntOp $Count $Count - 1
  ${If} $Count <= 0
    Call GoNext
    Return
  ${EndIf}
  ${If} ${FileExists} "$INSTDIR\runtime\python.exe"
    SendMessage $BtnGo ${WM_SETTEXT} 0 "STR:REPAIR IN $Count"
  ${Else}
    SendMessage $BtnGo ${WM_SETTEXT} 0 "STR:INSTALL IN $Count"
  ${EndIf}
FunctionEnd
Function StopCountdown           ; the user is choosing something: wait for INSTALL
  ${NSD_KillTimer} Countdown
  SendMessage $BtnGo ${WM_SETTEXT} 0 "STR:INSTALL"
FunctionEnd
Function GoCancel
  SendMessage $HWNDPARENT ${WM_CLOSE} 0 0
FunctionEnd
Function GoFinish               ; the last page: NSIS ignores WM_CLOSE there, so press its (hidden) Close button
  GetDlgItem $R0 $HWNDPARENT 1
  EnableWindow $R0 1
  SendMessage $HWNDPARENT ${WM_COMMAND} 1 0
FunctionEnd

Function WelcomeShow
  Call HideChrome
  nsDialogs::Create 1018
  Pop $Page
  SetCtlColors $Page ${C_TEXT} ${C_BG}

  !insertmacro IMAGE 0 0 760 220 "$PLUGINSDIR\hero.bmp" $ImgHero

  !insertmacro LABEL 56 222 640 40 "Install Steady" $FTitle ${C_TEXT} ${C_BG}
  !insertmacro LABEL 56 264 650 60 "The free, offline video, photo and sound editor (public beta). Everything it needs is inside this file. Two AI tools fetch their model the first time you use them. No account." $FBody ${C_MUTED} ${C_BG}

  !insertmacro LABEL 56 336 12 12 "" $FMonoB ${C_GREEN} ${C_GREEN}
  StrCpy $SqDesktop $R9
  ${NSD_OnClick} $R9 ToggleDesktop
  !insertmacro LABEL 80 330 600 24 "" $FMonoB ${C_TEXT} ${C_BG}
  StrCpy $LblDesktop $R9
  ${NSD_OnClick} $R9 ToggleDesktop
  !insertmacro LABEL 56 364 12 12 "" $FMonoB ${C_GREEN} ${C_GREEN}
  StrCpy $SqStart $R9
  ${NSD_OnClick} $R9 ToggleStart
  !insertmacro LABEL 80 358 600 24 "" $FMonoB ${C_TEXT} ${C_BG}
  StrCpy $LblStart $R9
  ${NSD_OnClick} $R9 ToggleStart
  !insertmacro LABEL 56 392 12 12 "" $FMonoB ${C_GREEN} ${C_GREEN}
  StrCpy $SqLaunch $R9
  ${NSD_OnClick} $R9 ToggleLaunch
  !insertmacro LABEL 80 386 640 24 "" $FMonoB ${C_TEXT} ${C_BG}
  StrCpy $LblLaunch $R9
  ${NSD_OnClick} $R9 ToggleLaunch
  Call RefreshOpts

  ; install location
  !insertmacro LABEL 56 430 120 20 "INSTALL TO" $FMono ${C_FAINT} ${C_BG}
  !insertmacro LABEL 56 450 560 22 "$INSTDIR" $FMono ${C_MUTED} ${C_BG}
  StrCpy $LblPath $R9
  !insertmacro LABEL 620 450 90 22 "CHANGE" $FMonoB ${C_GREEN} ${C_BG}
  ${NSD_OnClick} $R9 ChangeDir

  ; hairline + buttons
  !insertmacro CTL "STATIC" 0x50000000 0 0 488 760 1 ""
  SetCtlColors $R9 "" 2A2F35
  !insertmacro LABEL 470 510 90 30 "CANCEL" $FMonoB ${C_MUTED} ${C_BG}
  ${NSD_AddStyle} $R9 0x201
  ${NSD_OnClick} $R9 GoCancel
  !insertmacro BUTTON 566 504 160 42 "INSTALL IN 5" ${C_INK} ${C_GREEN} GoNext
  StrCpy $BtnGo $R9

  ; repairing an existing install?
  ${If} ${FileExists} "$INSTDIR\runtime\python.exe"
    SendMessage $R9 ${WM_SETTEXT} 0 "STR:REPAIR IN 5"
  ${EndIf}
  ; express install: it starts by itself after a 5-second countdown; touching any option stops the countdown
  StrCpy $Count 5
  ${IfNot} ${Silent}
  ${AndIf} $Preview == 0
    ${NSD_CreateTimer} Countdown 1000
  ${EndIf}
  nsDialogs::Show
  ${NSD_FreeImage} $ImgHero
FunctionEnd

; ------------------------------------------------------------------- install page
Function StepState   ; $0 = step label, $1 = 0 pending / 1 running / 2 done / 3 failed
  ${If} $1 == 1
    SetCtlColors $0 ${C_TEXT} ${C_BG}
  ${ElseIf} $1 == 2
    SetCtlColors $0 ${C_GREEN} ${C_BG}
  ${ElseIf} $1 == 3
    SetCtlColors $0 ${C_RED} ${C_BG}
  ${Else}
    SetCtlColors $0 ${C_FAINT} ${C_BG}
  ${EndIf}
  System::Call 'user32::InvalidateRect(p r0, p 0, i 1)'
FunctionEnd

!macro MakeLabel X Y W H TEXT FONT FG
  !insertmacro PX $1 ${X}
  !insertmacro PX $2 ${Y}
  !insertmacro PX $3 ${W}
  !insertmacro PX $4 ${H}
  System::Call 'user32::CreateWindowEx(i 0, t "STATIC", t "${TEXT}", i 0x50000000, i r1, i r2, i r3, i r4, p $Page, p 0, p 0, p 0)p.s'
  Pop $R9
  SendMessage $R9 ${WM_SETFONT} ${FONT} 1
  SetCtlColors $R9 ${FG} ${C_BG}
!macroend

Function InstShow
  Call HideChrome
  FindWindow $Page "#32770" "" $HWNDPARENT
  SetCtlColors $Page ${C_TEXT} ${C_BG}
  ; the stock page is created at the stock size: stretch it over the whole window
  !insertmacro PX $1 ${WIN_W}
  !insertmacro PX $2 ${WIN_H}
  System::Call 'user32::SetWindowPos(p $Page, p 0, i 0, i 0, i r1, i r2, i 0x14)'
  GetDlgItem $0 $HWNDPARENT 1018
  System::Call 'user32::SetWindowPos(p r0, p 0, i 0, i 0, i r1, i r2, i 0x14)' 
  ; stock controls: hide the text/bar/button, keep the log
  GetDlgItem $0 $Page 1006
  ShowWindow $0 ${SW_HIDE}
  GetDlgItem $0 $Page 1004
  ShowWindow $0 ${SW_HIDE}
  GetDlgItem $0 $Page 1027
  ShowWindow $0 ${SW_HIDE}
  ; the log: a dark terminal under the progress
  GetDlgItem $Log $Page 1016
  !insertmacro PX $1 48
  !insertmacro PX $2 300
  !insertmacro PX $3 664
  !insertmacro PX $4 236
  System::Call 'user32::SetWindowPos(p $Log, p 0, i r1, i r2, i r3, i r4, i 0x14)'
  SendMessage $Log ${WM_SETFONT} $FMono 1
  SetCtlColors $Log ${C_MUTED} ${C_PANEL}
  ; drop the listview's sunken border and header for a flat look
  System::Call 'user32::GetWindowLong(p $Log, i -20)i.r0'
  IntOp $0 $0 & 0xFFFFFDFF
  System::Call 'user32::SetWindowLong(p $Log, i -20, i r0)'
  SendMessage $Log 0x1001 0 ${CR_PANEL}      ; LVM_SETBKCOLOR
  SendMessage $Log 0x1026 0 ${CR_PANEL}      ; LVM_SETTEXTBKCOLOR
  SendMessage $Log 0x1024 0 0x00A8A19A       ; LVM_SETTEXTCOLOR (muted)
  System::Call 'uxtheme::SetWindowTheme(p $Log, w "DarkMode_Explorer", p 0)'   ; dark scrollbar (Windows 10/11)

  ; our own controls, as children of the instfiles page
  !insertmacro PX $1 760
  !insertmacro PX $2 120
  System::Call 'user32::LoadImage(p 0, t "$PLUGINSDIR\header.bmp", i 0, i r1, i r2, i 0x10)p.r5'
  System::Call 'user32::CreateWindowEx(i 0, t "STATIC", t "", i 0x5000000E, i 0, i 0, i r1, i r2, p $Page, p 0, p 0, p 0)p.r6'
  SendMessage $6 0x172 0 $5                  ; STM_SETIMAGE

  !insertmacro MakeLabel 48 128 640 40 "Installing Steady" $FTitle ${C_TEXT}
  !insertmacro MakeLabel 48 172 664 22 "Starting..." $FBody ${C_MUTED}
  StrCpy $StatusLbl $R9
  !insertmacro MakeLabel 48 210 128 20 "01  FILES" $FMonoB ${C_FAINT}
  StrCpy $StepLbl1 $R9
  !insertmacro MakeLabel 176 210 128 20 "02  PYTHON" $FMonoB ${C_FAINT}
  StrCpy $StepLbl2 $R9
  !insertmacro MakeLabel 304 210 140 20 "03  PACKAGES" $FMonoB ${C_FAINT}
  StrCpy $StepLbl3 $R9
  !insertmacro MakeLabel 444 210 140 20 "04  AI MODELS" $FMonoB ${C_FAINT}
  StrCpy $StepLbl4 $R9
  !insertmacro MakeLabel 584 210 140 20 "05  FINISH" $FMonoB ${C_FAINT}
  StrCpy $StepLbl5 $R9

  ; progress: drawn by hand (two flat rectangles) so it is green on dark on every Windows version
  !insertmacro MakeLabel 48 246 664 6 "" $FMono 2A2F35
  SetCtlColors $R9 2A2F35 2A2F35
  !insertmacro MakeLabel 48 246 0 6 "" $FMono ${C_GREEN}
  SetCtlColors $R9 ${C_GREEN} ${C_GREEN}
  StrCpy $Bar $R9
  StrCpy $Busy 0
  !insertmacro MakeLabel 48 272 664 20 "INSTALL LOG" $FMono ${C_FAINT}
FunctionEnd


Function InstLeave
FunctionEnd

Function InstPre
  ${If} $Preview == 1             ; /previewfinish: QA screenshots of the finish page without installing
    Abort
  ${EndIf}
FunctionEnd

; progress helpers used from the section ------------------------------------------------
!macro Status TEXT
  SendMessage $StatusLbl ${WM_SETTEXT} 0 "STR:${TEXT}"
  DetailPrint "${TEXT}"
!macroend
!macro Progress N               ; N of 1000
  IntOp $R5 664 * ${N}
  IntOp $R5 $R5 / 1000
  !insertmacro PX $R5 $R5
  !insertmacro PX $R6 6
  System::Call 'user32::SetWindowPos(p $Bar, p 0, i 0, i 0, i R5, i R6, i 0x16)'
!macroend
!macro Step LBL STATE
  StrCpy $0 ${LBL}
  StrCpy $1 ${STATE}
  ${If} $1 == 1
    StrCpy $CurStep $0
  ${EndIf}
  Call StepState
!macroend
!macro FailIf CODE MSG
  ${If} ${CODE} != 0
    StrCpy $Failed 1
    StrCpy $FailMsg "${MSG}"
    Goto done
  ${EndIf}
!macroend

; ------------------------------------------------------------------- finish page
Function Launch
  ${If} $Count != 99              ; already opened by itself
    Exec '"$LaunchExe" $LaunchArgs'
  ${EndIf}
  Call GoFinish
FunctionEnd
Function OpenLog
  ExecShell "open" "$INSTDIR\install-log.txt"
FunctionEnd

Function AutoClose
  ${NSD_KillTimer} AutoClose
  Call GoFinish
FunctionEnd

Function FinishShow
  Call HideChrome
  GetDlgItem $R0 $HWNDPARENT 2
  EnableWindow $R0 1
  System::Call 'user32::GetSystemMenu(p $HWNDPARENT, i 0)p.r0'
  System::Call 'user32::EnableMenuItem(p r0, i 0xF060, i 0)'      ; SC_CLOSE, MF_ENABLED
  nsDialogs::Create 1018
  Pop $Page
  SetCtlColors $Page ${C_TEXT} ${C_BG}
  ${If} $Failed == 1
    !insertmacro IMAGE 0 0 760 220 "$PLUGINSDIR\hero.bmp" $ImgHero
    !insertmacro LABEL 56 226 640 40 "Setup could not finish" $FTitle ${C_TEXT} ${C_BG}
    !insertmacro LABEL 56 272 650 70 "$FailMsg$\r$\n$\r$\nRun Setup again to repair. If it keeps failing, send install-log.txt (SHOW THE LOG)." $FBody ${C_MUTED} ${C_BG}
    !insertmacro CTL "STATIC" 0x50000000 0 0 488 760 1 ""
    SetCtlColors $R9 "" 2A2F35
    !insertmacro LABEL 380 510 170 30 "SHOW THE LOG" $FMonoB ${C_MUTED} ${C_BG}
    ${NSD_AddStyle} $R9 0x201
    ${NSD_OnClick} $R9 OpenLog
    !insertmacro BUTTON 566 504 160 42 "CLOSE" ${C_INK} ${C_TEXT} GoFinish
  ${Else}
    !insertmacro IMAGE 0 0 760 220 "$PLUGINSDIR\finish.bmp" $ImgHero
    !insertmacro LABEL 56 226 640 40 "Steady is ready" $FTitle ${C_TEXT} ${C_BG}
    !insertmacro LABEL 56 272 650 66 "Everything is installed and Steady is opening. From now on it works fully offline.$\r$\nThe first time, a short setup and a guided tour show you around." $FBody ${C_MUTED} ${C_BG}
    !insertmacro LABEL 56 352 650 22 "INSTALLED TO  $INSTDIR" $FMono ${C_FAINT} ${C_BG}
    !insertmacro CTL "STATIC" 0x50000000 0 0 488 760 1 ""
    SetCtlColors $R9 "" 2A2F35
    !insertmacro LABEL 470 510 90 30 "CLOSE" $FMonoB ${C_MUTED} ${C_BG}
    ${NSD_AddStyle} $R9 0x201
    ${NSD_OnClick} $R9 GoFinish
    !insertmacro BUTTON 566 504 160 42 "OPEN STEADY" ${C_INK} ${C_GREEN} Launch
    ${If} $Preview == 0
    ${AndIf} $OptLaunch == 1
      ; Steady opens by itself; this window closes a few seconds later
      SendMessage $R9 ${WM_SETTEXT} 0 "STR:OPENING..."
      Exec '"$LaunchExe" $LaunchArgs'
      StrCpy $Count 99
      ${NSD_CreateTimer} AutoClose 4000
    ${EndIf}
  ${EndIf}
  nsDialogs::Show
  ${NSD_FreeImage} $ImgHero
FunctionEnd

Function .onUserAbort
  ; closing from the finish page is not an abort; elsewhere, confirm
  ${If} $Failed == 1
    Return
  ${EndIf}
FunctionEnd

; ===================================================================================== install
Section "Steady" SecMain
  SetDetailsPrint listonly
  SetOutPath "$INSTDIR"
  StrCpy $Failed 0
  ${If} ${Silent}
    Sleep 3000                               ; an update started from inside Steady: let Steady close its files first
  ${EndIf}

  ; ---------------------------------------------------------------- 1. app files
  !insertmacro Step $StepLbl1 1
  !insertmacro Status "Copying Steady..."
  !insertmacro Progress 20
  RMDir /r "$INSTDIR\app\steady"
  SetOutPath "$INSTDIR\app"
  File "${SRC}\run.py"
  File "${SRC}\cli.py"
  File "${SRC}\README.md"
  File /r /x __pycache__ "${SRC}\steady"
  SetOutPath "$INSTDIR\app\assets"
  File /r /x sam /x lama /x __pycache__ "${SRC}\assets\*.*"
  SetOutPath "$INSTDIR\app\tools"
  File "${SRC}\tools\selftest.py"
  File "${SRC}\tools\make_demo.py"
  File "${SRC}\tools\post.py"
  File "${SRC}\tools\ui_shots.py"
  File "${SRC}\tools\verify_install.py"
  !insertmacro Progress 80
  !insertmacro Step $StepLbl1 2

  ; ---------------------------------------------------------------- 2. Python (private)
  !insertmacro Step $StepLbl2 1
  !insertmacro Status "Installing a private Python 3.12 for Steady..."
  RMDir /r "$INSTDIR\runtime"
  SetOutPath "$INSTDIR\runtime"
  File /r /x site-packages "${PAYLOAD}\runtime\*.*"
  File "${SRC}\installer\launcher\Steady.exe"
  !insertmacro Progress 200
  !insertmacro Step $StepLbl2 2

  ; ---------------------------------------------------------------- 3. packages
  !insertmacro Step $StepLbl3 1
  !insertmacro Status "Installing Qt, OpenCV, NumPy, SciPy, ONNX Runtime, FFmpeg..."
  SetOutPath "$INSTDIR\runtime\Lib\site-packages"
  File /r "${PAYLOAD}\runtime\Lib\site-packages\*.*"
  !insertmacro Progress 700
  !insertmacro Step $StepLbl3 2

  ; ---------------------------------------------------------------- 4. AI models
  !insertmacro Step $StepLbl4 1
  !insertmacro Status "Installing the AI models (selection, fill, upscaling)..."
  SetOutPath "$INSTDIR\app\assets\models\sam"
  File "${PAYLOAD}\models\sam\vit_b-encoder-quant.onnx"
  File "${PAYLOAD}\models\sam\vit_b-decoder-quant.onnx"
  SetOutPath "$INSTDIR\app\assets\models\lama"
  File "${PAYLOAD}\models\lama\lama_fp32.onnx"
  !insertmacro Progress 880
  !insertmacro Step $StepLbl4 2

  ; ---------------------------------------------------------------- 5. check + shortcuts + uninstaller
  !insertmacro Step $StepLbl5 1
  !insertmacro Status "Checking that everything loads..."
  ; no quote characters inside the Python code: NSIS strings cannot escape them
  SetOutPath "$INSTDIR\app"
  nsExec::ExecToLog '"$INSTDIR\runtime\python.exe" -c "import cv2, numpy, scipy, PySide6.QtWidgets, onnxruntime, imageio_ffmpeg; print(cv2.__version__, PySide6.__version__, onnxruntime.__version__, onnxruntime.get_available_providers())"'
  Pop $0
  !insertmacro FailIf $0 "Steady's components are installed, but they do not load on this PC (see install-log.txt)."
  nsExec::ExecToLog '"$INSTDIR\runtime\python.exe" -c "import steady.app, steady.fx, steady.looks, steady.palette; print(steady.app.__name__, 1)"'
  Pop $0
  !insertmacro FailIf $0 "Steady's own files do not load on this PC (see install-log.txt)."
  ; Steady.exe runs Python inside its own process. If it ever fails on this PC, fall back to pythonw.exe.
  StrCpy $LaunchExe "$INSTDIR\runtime\pythonw.exe"
  StrCpy $LaunchArgs '"$INSTDIR\app\run.py"'
  nsExec::ExecToLog '"$INSTDIR\runtime\Steady.exe" -c "import sys, steady; print(sys.executable)"'
  Pop $0
  ${If} $0 == 0
    StrCpy $LaunchExe "$INSTDIR\runtime\Steady.exe"
    StrCpy $LaunchArgs ""
  ${Else}
    DetailPrint "Steady.exe check failed ($0) - shortcuts use pythonw.exe"
  ${EndIf}
  nsExec::ExecToLog '"$INSTDIR\runtime\python.exe" -m compileall -q "$INSTDIR\app\steady"'
  Pop $0

  !insertmacro Status "Creating shortcuts..."
  SetOutPath "$INSTDIR\app"
  ${If} $OptDesktop == 1
    CreateShortCut "$DESKTOP\Steady.lnk" "$LaunchExe" "$LaunchArgs" "$INSTDIR\app\assets\steady.ico" 0
  ${EndIf}
  ${If} $OptStart == 1
    CreateShortCut "$SMPROGRAMS\Steady.lnk" "$LaunchExe" "$LaunchArgs" "$INSTDIR\app\assets\steady.ico" 0
  ${EndIf}
  ; a launcher in the folder itself too
  FileOpen $9 "$INSTDIR\Steady.cmd" w
  FileWrite $9 '@start "" "%~dp0runtime\Steady.exe"$\r$\n'
  FileClose $9

  WriteUninstaller "$INSTDIR\Uninstall Steady.exe"
  WriteRegStr HKCU "${UNINST_KEY}" "DisplayName" "Steady"
  WriteRegStr HKCU "${UNINST_KEY}" "DisplayVersion" "${VLABEL}"
  WriteRegStr HKCU "${UNINST_KEY}" "Publisher" "${PUBLISHER}"
  WriteRegStr HKCU "${UNINST_KEY}" "DisplayIcon" "$INSTDIR\runtime\Steady.exe"
  WriteRegStr HKCU "${UNINST_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINST_KEY}" "UninstallString" '"$INSTDIR\Uninstall Steady.exe"'
  WriteRegDWORD HKCU "${UNINST_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINST_KEY}" "NoRepair" 1
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  WriteRegDWORD HKCU "${UNINST_KEY}" "EstimatedSize" $0
  !insertmacro Progress 1000
  !insertmacro Step $StepLbl5 2
  !insertmacro Status "Done."

  done:
  ${If} $Failed == 1
    !insertmacro Status "$FailMsg"
    StrCpy $0 $CurStep                       ; the step that was running turns red
    StrCpy $1 3
    Call StepState
  ${EndIf}
  SetAutoClose true                          ; always move on to the finish page (it has the CLOSE button)
  ; keep a copy of the log (the list view) next to the install
  Call DumpLog
SectionEnd

; write the visible log to install-log.txt (from the NSIS wiki "Dump log to file", list-view version)
Function DumpLog
  Push $5
  Push $6
  Push $7
  FileOpen $5 "$INSTDIR\install-log.txt" "w"
  SendMessage $Log 0x1004 0 0 $6            ; LVM_GETITEMCOUNT
  System::Alloc 4096
  Pop $7
  StrCpy $0 0
  ${While} $0 < $6
    ; LVITEMW on x64: five ints, padding, the text pointer, its size, then fields we leave zero
    System::Call "*(i 0, i 0, i 0, i 0, i 0, i 0, p r7, i 4096, i 0, p 0, i 0, i 0, i 0, i 0, p 0, p 0)p.r1"
    SendMessage $Log 0x1073 $0 $1            ; LVM_GETITEMTEXTW
    System::Call "*$7(&w4096 .r2)"
    FileWrite $5 "$2$\r$\n"
    System::Free $1
    IntOp $0 $0 + 1
  ${EndWhile}
  System::Free $7
  FileClose $5
  Pop $7
  Pop $6
  Pop $5
FunctionEnd

; ===================================================================================== uninstall
Function un.onGUIInit
  System::Call 'dwmapi::DwmSetWindowAttribute(p $HWNDPARENT, i 20, *i 1, i 4)'
FunctionEnd

Function un.onInit
  MessageBox MB_YESNO|MB_ICONQUESTION "Remove Steady?$\r$\n$\r$\nYour videos, photos and saved projects are not touched." IDYES +2
  Abort
FunctionEnd

Section "Uninstall"
  Delete "$DESKTOP\Steady.lnk"
  Delete "$SMPROGRAMS\Steady.lnk"
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\runtime"
  Delete "$INSTDIR\Steady.cmd"
  Delete "$INSTDIR\install-log.txt"
  Delete "$INSTDIR\Uninstall Steady.exe"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${UNINST_KEY}"
SectionEnd

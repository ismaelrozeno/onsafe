; Instalador do Performance SST (Inno Setup 6) — NÃO pede administrador.
;
; Instala em %LOCALAPPDATA%\Programs\OnSafe (pasta do próprio usuário), cria atalhos no Menu Iniciar e na
; Área de Trabalho e aparece em Configurações > Aplicativos.
; Os dados ficam em %LOCALAPPDATA%\OnSafe (banco, login da OnSafety, configurações) e NUNCA são apagados
; por atualização nem por desinstalação.
;
; Não rode direto: use  python ferramentas/build.py  (ele passa a versão e gera o programa antes).

#ifndef Versao
  #define Versao "0.0.0"
#endif
#define Nome "Performance SST"
#define Exe "OnSafe.exe"

[Setup]
AppId={{46BE03E1-B036-4014-9AE8-1D2A2B43D001}
AppName={#Nome}
AppVersion={#Versao}
AppVerName={#Nome} {#Versao}
AppPublisher=SSMA Direcional DF
VersionInfoVersion={#Versao}
DefaultDirName={localappdata}\Programs\OnSafe
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=Prumo-Setup-{#Versao}
SetupIconFile=..\onsafe\recursos\icone.ico
UninstallDisplayIcon={app}\{#Exe}
UninstallDisplayName={#Nome}
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "atalho"; Description: "Criar atalho na Área de Trabalho"

[InstallDelete]
; Atualização: remove as bibliotecas da versão anterior antes de copiar as novas.
Type: filesandordirs; Name: "{app}\_internal"
; Até a 0.3.4 o programa se chamava OnSafe: tira os atalhos com o nome antigo (os novos são criados em [Icons]).
Type: files; Name: "{autoprograms}\OnSafe.lnk"
Type: files; Name: "{autodesktop}\OnSafe.lnk"
; Da 0.3.5 à 0.4.0 se chamava Prumo.
Type: files; Name: "{autoprograms}\Prumo.lnk"
Type: files; Name: "{autodesktop}\Prumo.lnk"

[Files]
Source: "..\build\dist\OnSafe\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Registry]
; "Abrir junto com o Windows": o próprio programa liga e desliga em Configurações › Segundo plano.
; Aqui só garante que o valor some ao desinstalar.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "OnSafe"; Flags: uninsdeletevalue

[Icons]
; O ícone vem do icone.ico e não do .exe: assim o Windows lê o ícone de novo quando ele mudar numa atualização.
Name: "{autoprograms}\{#Nome}"; Filename: "{app}\{#Exe}"; IconFilename: "{app}\_internal\recursos\icone.ico"
Name: "{autodesktop}\{#Nome}"; Filename: "{app}\{#Exe}"; IconFilename: "{app}\_internal\recursos\icone.ico"; Tasks: atalho

[Run]
; Instalação normal: caixinha "Abrir agora" no fim.
Filename: "{app}\{#Exe}"; Description: "Abrir o {#Nome}"; Flags: nowait postinstall skipifsilent
; Atualização automática (silenciosa, /REABRIR=1): abre o programa de novo sozinho.
Filename: "{app}\{#Exe}"; Flags: nowait; Check: Reabrir

[Code]
// O programa cria este mutex enquanto está aberto (onsafe/comum.py). Na atualização, espera até 20 s
// o programa terminar de fechar antes de trocar os arquivos.
function InitializeSetup(): Boolean;
var
  Tentativas: Integer;
begin
  Tentativas := 0;
  while CheckForMutexes('OnSafe_Executando') and (Tentativas < 80) do
  begin
    Sleep(250);
    Tentativas := Tentativas + 1;
  end;
  Result := True;
end;

function Reabrir(): Boolean;
begin
  Result := ExpandConstant('{param:REABRIR|0}') = '1';
end;

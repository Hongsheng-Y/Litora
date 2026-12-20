"""Build from the CPython embeddable runtime, WebView2 SDK and WiX 3 binaries."""
import hashlib
import json
import os
from pathlib import Path
import py_compile
import shutil
import subprocess
import sys
from xml.sax.saxutils import quoteattr
import uuid
import zipfile

root=Path(__file__).resolve().parents[2]
os.chdir(root)
work=Path(sys.argv[1]).resolve()
stage=work/'stage'
out=work.parent/'outputs'
dist=work/'package'
dist.mkdir(exist_ok=True)
site=stage/'runtime/Lib/site-packages'
csc=Path(os.environ['WINDIR'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
def run(args):
    result=subprocess.run([str(v) for v in args],capture_output=True)
    if result.returncode:
        print((result.stdout+result.stderr).decode('utf8','replace')[-1800:])
        raise RuntimeError(args[0])

def deps():
    for module in site.rglob('*.py'):
        if {'tests','test','__pycache__'} & set(module.parts):continue
        if not module.with_suffix('.pyc').is_file():
            raise ValueError(f'Uncompiled dependency {module.relative_to(site)}')
    for p in (stage/'runtime').glob('*'):
        if p.is_file() and p.suffix in ('.exe','.dll','.pyd','.zip','.txt'):
            (dist/'runtime').mkdir(exist_ok=True)
            shutil.copyfile(p,dist/'runtime'/p.name)
    for p in stage.glob('*.dll'):shutil.copyfile(p,dist/p.name)
    (dist/'runtime/python312._pth').write_text('python312.zip\n.\nLib/site-packages\npackages.zip\n..\nimport site\n',encoding='ascii')
    with zipfile.ZipFile(dist/'runtime/packages.zip','w',compression=zipfile.ZIP_DEFLATED,compresslevel=3) as z:
        for path in site.rglob('*'):
            if not path.is_file():continue
            rel=path.relative_to(site)
            if {'tests','test','__pycache__','include','bin','examples','_pyinstaller'} & set(rel.parts):continue
            if path.suffix in ('.py','.pyi','.h','.exe','.lib','.obj','.cpp','.c','.f','.f90','.pxd','.bat','.cmd','.ps1','.pdb'):continue
            if path.name in ('RECORD','INSTALLER','REQUESTED','direct_url.json'):continue
            if rel.parts[0].endswith('.dist-info'):
                if any(k in str(rel).upper() for k in ('LICENSE','COPYING','NOTICE','AUTHORS')):
                    dest=dist/'licenses'/rel
                    dest.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copyfile(path,dest)
                if path.name in ('METADATA','entry_points.txt'):z.write(path,rel.as_posix())
                continue
            if rel.parts[0]=='tzdata' or (rel.parts[0] in ('anthropic','openai','h11','httpcore2','httpx2','anyio','requests','urllib3','idna','dotenv','docstring_parser','packaging','sniffio','typing_inspection') and path.suffix=='.pyc'):
                z.write(path,rel.as_posix())
            elif path.suffix in ('.pyc','.dll','.pyd','.pem','.gz','.json','.dat','.txt','.bin') or path.name in ('VERSION','LICENSE'):
                dest=dist/'runtime/Lib/site-packages'/rel
                dest.parent.mkdir(exist_ok=True,parents=True)
                shutil.copyfile(path,dest)
    with zipfile.ZipFile(dist/'runtime/packages.zip','a') as z:
        for name in sorted({str(p)+'/' for n in z.namelist() for p in __import__('pathlib').PurePosixPath(n).parents if str(p)!='.'}):
            z.writestr(name,b'')
    print('Dependencies ready',flush=True)

def app():
    run([csc,'/nologo','/target:winexe','/platform:x64','/codepage:65001','/win32icon:'+str(root/'litora'/'Litora.ico'),f'/out:{dist}/Litora.exe',
         *[f'/reference:{x}' for x in stage.glob('Microsoft*.dll')],root/'litora'/'windows'/'App.cs'])
    for f in Path('litora').rglob('*.py'):
        if 'windows' in f.parts:continue
        dest=dist/f.with_suffix('.pyc')
        dest.parent.mkdir(parents=True,exist_ok=True)
        py_compile.compile(str(f),cfile=str(dest),dfile=str(f),doraise=True)
    with zipfile.ZipFile(dist/'litora/assets.zip','w',compression=zipfile.ZIP_DEFLATED) as z:
        for name in ('app.css','app.js','font.woff2','i18n.js','icons.svg','index.html',
                     'inter-license.txt','logo.svg','lucide-license.txt','md-license.txt','md.js','wave.svg'):
            z.writestr(name,(Path('litora/ui')/name).read_bytes())
    shutil.copyfile('LICENSE',dist/'LICENSE.txt')
    shutil.copytree('licenses',dist/'licenses',dirs_exist_ok=True)
    for f in Path('litora/ui').glob('*-license.txt'):shutil.copyfile(f,dist/'licenses'/f.name)
    shutil.copyfile('THIRD_PARTY_NOTICES.md',dist/'THIRD_PARTY_NOTICES.md')
    shutil.copyfile('litora/windows/requirements-win.txt',dist/'licenses/requirements-win.txt')
    (dist/'licenses/WebView2.txt').write_bytes(zipfile.ZipFile(work/'web.zip').read('LICENSE.txt'))
    print('Application ready',flush=True)

def msi():
    files=[p for p in dist.rglob('*') if p.is_file()]
    for p in files:
        name=p.name.lower()
        if (name.startswith(('.env', '.litora.env')) or '.env.' in name or
                name.endswith(('.env', '.db', '.db3', '.sqlite', '.sqlite3', '.pdf', '.py', '.key',
                               '.p12', '.pfx', '.log', '.har', '.dmp', '.jsonl')) or
                any(marker in name for marker in ('.db-', '.db.', '.sqlite-', '.sqlite3-'))):
            raise ValueError('Unexpected private or source file: '+p.name)
        if p.relative_to(dist).parts[0] not in {'litora','licenses','runtime'} and p.parent!=dist:
            raise ValueError('Unexpected directory: '+p.parent.name)
    for name in ('LICENSE.txt','THIRD_PARTY_NOTICES.md','licenses/requirements-win.txt','licenses/WebView2.txt'):
        if not (dist/name).is_file():raise ValueError('Missing notice: '+name)
    def ident(p):return 'x'+hashlib.sha256(p.relative_to(dist).as_posix().encode()).hexdigest()[:24]
    refs=[]
    def tree(folder):
        data=[]
        for f in sorted(folder.iterdir()):
            i=ident(f)
            if f.is_dir():
                data.append('<Directory Id="'+i+'" Name='+quoteattr(f.name)+'>'+tree(f)+'</Directory>')
            else:
                guid=str(uuid.uuid5(uuid.NAMESPACE_DNS,'litora.desktop.1.'+i))
                refs.append('<ComponentRef Id="c'+i+'"/>')
                data.append(f'<Component Id="c{i}" Guid="{guid}" Win64="yes"><File Id="{i}" Name={quoteattr(f.name)} Source={quoteattr(str(f))} KeyPath="yes" /></Component>')
        return ''.join(data)
    content=tree(dist)
    target=ident(dist/'Litora.exe')
    wx=work/'Litora.wxs'
    wx.write_text(f'''<?xml version="1.0" encoding="utf-8"?>
<Wix xmlns="http://schemas.microsoft.com/wix/2006/wi"><Product Id="*" Name="Litora" Language="1033" Version="1.6.3" Manufacturer="Litora" UpgradeCode="6189CC37-8D4A-454B-9A9B-8942EC280625">
<Package InstallerVersion="500" Compressed="yes" InstallScope="perUser" InstallPrivileges="limited" Platform="x64"/>
<MajorUpgrade Schedule="afterInstallExecute" AllowSameVersionUpgrades="yes" DowngradeErrorMessage="A newer version of Litora is already installed."/>
<MediaTemplate EmbedCab="yes" CompressionLevel="medium"/>
<Icon Id="LitoraIcon.exe" SourceFile={quoteattr(str(dist/'Litora.exe'))}/><Property Id="ARPPRODUCTICON" Value="LitoraIcon.exe"/>
<Directory Id="TARGETDIR" Name="SourceDir"><Directory Id="LocalAppDataFolder"><Directory Id="Programs" Name="Programs"><Directory Id="INSTALLDIR" Name="Litora">{content}</Directory></Directory></Directory>
<Directory Id="ProgramMenuFolder"><Component Id="LaunchMenu" Guid="1F54840B-E80A-47DF-ABDB-E3D2D5218309" Win64="yes">
<Shortcut Id="LitoraStart" Name="Litora" Target="[#{target}]" WorkingDirectory="INSTALLDIR" Icon="LitoraIcon.exe"/>
<RegistryValue Root="HKCU" Key="Software\\Litora" Name="StartMenu" Type="integer" Value="1" KeyPath="yes"/></Component></Directory>
<Directory Id="DesktopFolder"><Component Id="LaunchDesktop" Guid="9FCA745A-CEC3-48DA-98C2-30AC271867A6" Win64="yes">
<Shortcut Id="LitoraDesktop" Name="Litora" Target="[#{target}]" WorkingDirectory="INSTALLDIR" Icon="LitoraIcon.exe"/>
<RegistryValue Root="HKCU" Key="Software\\Litora" Name="Desktop" Type="integer" Value="1" KeyPath="yes"/></Component></Directory></Directory>
<Feature Id="Main" Title="Litora" Level="1"><ComponentRef Id="LaunchMenu"/><ComponentRef Id="LaunchDesktop"/>{''.join(refs)}</Feature>
<UIRef Id="WixUI_InstallDir"/><Property Id="WIXUI_INSTALLDIR" Value="INSTALLDIR"/>
<WixVariable Id="WixUILicenseRtf" Value={quoteattr(str(work/'License.rtf'))}/>
</Product></Wix>''',encoding='utf8')
    (work/'License.rtf').write_text(r'{\rtf1\ansi\deff0 {\fonttbl{\f0 Segoe UI;}}\f0\fs22 Litora 1.6.3\par Windows x64. Requires Microsoft Edge WebView2.\par\par '+Path('LICENSE').read_text('utf8').replace('\n',r'\par ')+'}',encoding='ascii',errors='replace')
    run([work/'wix/candle.exe','-nologo','-arch','x64','-out',work/'Litora.wixobj',wx])
    run([work/'wix/light.exe','-nologo','-sval','-spdb','-ext','WixUIExtension','-out',out/'Litora-1.6.3-x64.msi',work/'Litora.wixobj'])
    print('MSI ready',len(files))

if __name__=='__main__':
    if 'deps' in sys.argv:
        if any(dist.iterdir()):raise SystemExit('Use an empty package folder for a clean build.')
        deps()
    app()
    if 'msi' in sys.argv:msi()

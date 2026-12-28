# Installation helper only; the application remains four small Python files.
param([switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
$Root = [IO.Path]::GetFullPath($PSScriptRoot)
Set-Location -LiteralPath $Root
$Instance = Join-Path $Root 'instance'
$Downloads = Join-Path $Instance 'downloads'
$Venv = Join-Path $Root '.venv\Scripts\python.exe'
$LocalWorkbench = Join-Path $Instance 'workbench\PFiles64\MySQL\MySQL Workbench 8.0 CE\MySQLWorkbench.exe'
New-Item -ItemType Directory -Path $Instance -Force | Out-Null
Start-Transcript -Path (Join-Path $Instance 'setup.log') -Append | Out-Null
$env:PYTHONUTF8 = '1'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

function Fetch($Url, $Path, $Md5 = '') {
    if (-not (Test-Path -LiteralPath $Path)) {
        Write-Host "Downloading $([IO.Path]::GetFileName($Path)) ..."
        $Partial = "$Path.partial"
        $ProgressPreference = 'SilentlyContinue'
        Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $Partial
        Move-Item -LiteralPath $Partial -Destination $Path -Force
    }
    if ($Md5 -and (Get-FileHash -LiteralPath $Path -Algorithm MD5).Hash -ne $Md5) {
        throw "Download checksum failed: $Path. Remove this cached download and run setup again."
    }
}

function Verify-Signer($Path, $Publisher) {
    $Signature = Get-AuthenticodeSignature -LiteralPath $Path
    if ($Signature.Status -ne 'Valid' -or $Signature.SignerCertificate.Subject -notmatch $Publisher) {
        throw "Publisher verification failed: $Path. No installer was run."
    }
}

function Python-Works($Path) {
    if (-not $Path -or -not (Test-Path -LiteralPath $Path)) { return $false }
    try {
        & $Path -c "import sys,struct; sys.exit(0 if (3,10)<=sys.version_info[:2]<(3,15) and struct.calcsize('P')==8 else 1)" 2>$null
        return $LASTEXITCODE -eq 0
    } catch { return $false }
}

function Find-Workbench {
    $Locations = @($LocalWorkbench)
    foreach ($Base in @($env:ProgramW6432, $env:ProgramFiles, ${env:ProgramFiles(x86)})) {
        if ($Base) { $Locations += Join-Path $Base 'MySQL\MySQL Workbench 8.0 CE\MySQLWorkbench.exe' }
    }
    foreach ($Location in $Locations) { if (Test-Path -LiteralPath $Location) { return $Location } }
    return $null
}

function Run-Installer($Path, $Arguments, [switch]$Admin, $Label='Installer', $Log='') {
    $Options = @{FilePath=$Path; ArgumentList=$Arguments; Wait=$true; PassThru=$true; WindowStyle='Hidden'}
    if ($Admin) { $Options.Verb = 'RunAs' }
    $Result = Start-Process @Options
    if ($Result.ExitCode -notin @(0,3010,1641)) {
        $Details = if ($Log) { "Detailed log: $Log" } else { 'See instance/setup.log.' }
        throw "$Label failed with code $($Result.ExitCode). $Details"
    }
    if ($Result.ExitCode -in @(3010,1641)) { Write-Host 'Windows recommends a restart after setup.' }
}

# This code is passed to Python after dependencies are installed; no extra app module.
$DatabaseSetup = @'
import json, os, secrets, socket, subprocess, sys, time, uuid
from pathlib import Path
import xml.etree.ElementTree as ET
import pymysql

root = Path(sys.argv[1]).resolve()
server = Path(sys.argv[2]) if sys.argv[2] != '-' else None
check_only = sys.argv[3] == 'check'
os.chdir(root)
sys.path.insert(0, str(root))
folder = root / 'instance'
config_file, pending_file = folder/'mysql.json', folder/'mysql.pending.json'
data_dir, ini = folder/'mysql-data', folder/'mysql.ini'
pending = not config_file.exists()

def listening(port):
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=.3): return True
    except OSError: return False

if config_file.exists():
    config = json.loads(config_file.read_text(encoding='utf-8-sig'))
elif check_only:
    raise RuntimeError('MySQL is not configured yet. Run Setup FinTrack.bat.')
elif pending_file.exists():
    config = json.loads(pending_file.read_text(encoding='utf-8'))
else:
    if data_dir.exists() and any(data_dir.iterdir()):
        raise RuntimeError('Existing mysql-data has no credentials file. Restore instance/mysql.json; setup will not reset the data.')
    port = next((port for port in range(3306,3327) if not listening(port)), None)
    if port is None: raise RuntimeError('No free local MySQL port was found between 3306 and 3326.')
    if not server or not server.is_file(): raise RuntimeError('The MySQL server download is missing.')
    config = dict(enabled=True, host='127.0.0.1', port=port, database='Personal Expense Tracker', user='root', password=secrets.token_hex(24), server_executable=str(server))
    pending_file.write_text(json.dumps(config,indent=2),encoding='utf-8')

if not config.get('enabled'): raise RuntimeError('MySQL is disabled in instance/mysql.json.')
local = config['host'] in ('127.0.0.1','localhost') and bool(config.get('server_executable'))
if local and not check_only:
    executable = Path(config['server_executable'])
    if not executable.is_file():
        # Relocate the same bundled version; never silently upgrade an existing data directory.
        executable = folder/'mysql-server'/executable.parent.parent.name/'bin/mysqld.exe'
    if not executable.is_file(): raise RuntimeError('The configured MySQL version is missing. Restore its mysql-server folder or use a clean setup package.')
    config['server_executable'] = str(executable)
    ini.write_text('[mysqld]\n'+f'basedir="{executable.parent.parent.as_posix()}"\ndatadir="{data_dir.as_posix()}"\nbind-address=127.0.0.1\nport={int(config["port"])}\nmysqlx=0\nlog-error=mysql-error.log\n',encoding='utf-8')
    if pending and not (data_dir/'mysql').is_dir():
        print('Initialising the project-local MySQL data directory...')
        result = subprocess.run([str(executable),'--defaults-file='+str(ini),'--initialize-insecure'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW,timeout=180)
        if result.returncode: raise RuntimeError('MySQL initialisation failed. See instance/mysql-data/mysql-error.log. Existing data was not deleted.')
    init_file = folder/'mysql-root-init.sql'
    if not listening(int(config['port'])):
        arguments = [str(executable),'--defaults-file='+str(ini)]
        if pending:
            init_file.write_text("ALTER USER 'root'@'localhost' IDENTIFIED BY '"+config['password']+"';\n",encoding='utf-8')
            arguments.append('--init-file='+init_file.as_posix())
        subprocess.Popen(arguments,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)

connection = None
for attempt in range(45 if not check_only else 1):
    try:
        connection = pymysql.connect(host=config['host'],port=int(config['port']),user=config['user'],password=config['password'],charset='utf8mb4',autocommit=True,connect_timeout=2)
        break
    except pymysql.Error:
        if check_only: break
        time.sleep(1)
if connection is None:
    raise RuntimeError('Cannot log in to MySQL. Check instance/mysql.json and mysql-data/mysql-error.log. Setup will not reset an existing password.')
try:
    with connection.cursor() as cursor:
        database = config['database'].replace('`','``')
        if not check_only: cursor.execute('CREATE DATABASE IF NOT EXISTS `'+database+'` CHARACTER SET utf8mb4')
        cursor.execute('USE `'+database+'`')
        cursor.execute("SELECT COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=%s AND TABLE_NAME='transactions'",(config['database'],))
        columns = {row[0] for row in cursor.fetchall()}
        if columns and 'category' not in columns:
            raise RuntimeError('This database uses the older full-feature schema. No data was changed. Use the reduced database or a fresh setup folder.')
finally:
    connection.close()
if not check_only:
    temporary = config_file.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(config,indent=2),encoding='utf-8')
    temporary.replace(config_file)
    pending_file.unlink(missing_ok=True)
    (folder/'mysql-root-init.sql').unlink(missing_ok=True)

from app import create_app
from database import query
app = create_app({'MYSQL':config})
with app.app_context():
    tables = query('SHOW TABLES')
    print('Database ready:',config['database'],'| Tables:',len(tables),'| Port:',config['port'])
assert app.test_client().get('/login').status_code == 200

if not check_only:
    # Add a named Workbench connection, preserving any existing personal connections.
    profile = Path(os.environ['APPDATA'])/'MySQL/Workbench/connections.xml'
    if profile.exists():
        tree = ET.parse(profile)
        document = tree.getroot()
        items = document.find('value')
    else:
        document = ET.Element('data',grt_format='2.0')
        items = ET.SubElement(document,'value',{'type':'list','content-type':'object','content-struct-name':'db.mgmt.Connection'})
        tree = ET.ElementTree(document)
    name = 'FinTrack - '+config['database']
    exists = any(node.find("value[@key='name']") is not None and node.find("value[@key='name']").text == name for node in items)
    if not exists:
        node = ET.SubElement(items,'value',{'type':'object','struct-name':'db.mgmt.Connection','id':'{'+str(uuid.uuid4()).upper()+'}'})
        ET.SubElement(node,'link',{'type':'object','struct-name':'db.mgmt.Driver','key':'driver'}).text='com.mysql.rdbms.mysql.driver.native'
        ET.SubElement(node,'value',{'type':'string','key':'name'}).text=name
        ET.SubElement(node,'value',{'type':'string','key':'hostIdentifier'}).text='Mysql@'+config['host']+':'+str(config['port'])
        ET.SubElement(node,'value',{'type':'int','key':'isDefault'}).text='0'
        ET.SubElement(node,'value',{'type':'dict','key':'modules'})
        params = ET.SubElement(node,'value',{'type':'dict','key':'parameterValues'})
        for key,value in dict(hostName=config['host'],port=int(config['port']),userName=config['user'],schema=config['database'],password='',useSSL=1).items():
            ET.SubElement(params,'value',{'type':'int' if isinstance(value,int) else 'string','key':key}).text=str(value)
        profile.parent.mkdir(parents=True,exist_ok=True)
        if profile.exists():
            import shutil
            shutil.copy2(profile,profile.with_name('connections.before-fintrack-'+str(int(time.time()))+'.xml'))
        tree.write(profile,encoding='utf-8',xml_declaration=True)
print('Flask login page: OK. Password remains private in instance/mysql.json.')
'@

try {
    if ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64') { throw 'This setup supports 64-bit Intel/AMD Windows 10/11. BAT installers do not run on macOS/Linux.' }
    if ($CheckOnly) {
        if (-not (Python-Works $Venv)) { throw 'The Python environment is missing or incompatible.' }
        $DatabaseSetup | & $Venv - $Root '-' 'check'
        if ($LASTEXITCODE -ne 0) { throw 'Database/application check failed.' }
        if (-not (Find-Workbench)) { throw 'FinTrack/MySQL are ready, but the optional MySQL Workbench viewer is missing.' }
        Write-Host 'Existing setup checks passed.'
        exit 0
    }
    New-Item -ItemType Directory -Path $Downloads -Force | Out-Null
    Write-Host '[1/5] Preparing Python...'
    $Python = $null
    $Candidates = @($Venv, (Join-Path $Instance 'python\python.exe'))
    $Launcher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($Launcher) {
        try {
            $Located = & $Launcher.Source -3 -c 'import sys; print(sys.executable)' 2>$null
            if ($LASTEXITCODE -eq 0) { $Candidates += $Located }
        } catch { Write-Host 'Python launcher has no usable interpreter; checking other locations.' }
    }
    $OnPath = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($OnPath -and $OnPath.Source -notlike '*\Microsoft\WindowsApps\*') { $Candidates += $OnPath.Source }
    foreach ($Registry in @('HKCU:\Software\Python\PythonCore\*\InstallPath','HKLM:\Software\Python\PythonCore\*\InstallPath')) {
        foreach ($Key in (Get-Item $Registry -ErrorAction SilentlyContinue)) {
            $Directory = $Key.GetValue('')
            if ($Directory) { $Candidates += Join-Path $Directory 'python.exe' }
        }
    }
    foreach ($Candidate in $Candidates) { if (Python-Works $Candidate) { $Python=$Candidate; break } }
    if (-not $Python) {
        $Installer = Join-Path $Downloads 'python-3.12.10-amd64.exe'
        Fetch 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe' $Installer
        Verify-Signer $Installer 'Python Software Foundation'
        $PythonLog = Join-Path $Instance 'python-install.log'
        Run-Installer $Installer ('/quiet /log "'+$PythonLog+'" InstallAllUsers=0 Include_launcher=0 Include_test=0 PrependPath=0 Include_pip=1 TargetDir="'+(Join-Path $Instance 'python')+'"') -Label 'Python installer' -Log $PythonLog
        $Python = Join-Path $Instance 'python\python.exe'
        if (-not (Python-Works $Python)) { throw 'Python installation did not finish successfully.' }
    }
    if (-not (Python-Works $Venv)) {
        $VenvFolder = Join-Path $Root '.venv'
        if (Test-Path -LiteralPath $VenvFolder) {
            # Rename only this verified project environment; never delete a copied environment.
            if ([IO.Path]::GetFullPath($VenvFolder) -ne (Join-Path $Root '.venv')) { throw 'Unexpected environment path.' }
            Rename-Item -LiteralPath $VenvFolder -NewName ('.venv-before-setup-'+(Get-Date -Format yyyyMMddHHmmss))
        }
        & $Python -m venv (Join-Path $Root '.venv')
        if ($LASTEXITCODE -ne 0) { throw 'Could not create the Python virtual environment.' }
    }
    Write-Host '[2/5] Installing application requirements...'
    & $Venv -m pip install --disable-pip-version-check -r (Join-Path $Root 'requirements.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Python requirements could not be installed. Check your internet connection.' }
    & $Venv -m pip check
    if ($LASTEXITCODE -ne 0) { throw 'Python package verification failed.' }

    Write-Host '[3/5] Preparing MySQL and its Windows runtime...'
    $Runtime = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64' -ErrorAction SilentlyContinue
    if (-not $Runtime -or $Runtime.Installed -ne 1) {
        $Redist = Join-Path $Downloads 'vc_redist.x64.exe'
        Fetch 'https://aka.ms/vc14/vc_redist.x64.exe' $Redist
        Verify-Signer $Redist 'Microsoft Corporation'
        $RuntimeLog = Join-Path $Instance 'vc-runtime-install.log'
        Run-Installer $Redist ('/install /quiet /norestart /log "'+$RuntimeLog+'"') -Admin -Label 'Microsoft Visual C++ runtime' -Log $RuntimeLog
    }
    $Server = $null
    $ConfigFile = Join-Path $Instance 'mysql.json'
    if (Test-Path -LiteralPath $ConfigFile) {
        $Config = Get-Content -LiteralPath $ConfigFile -Raw | ConvertFrom-Json
        if ($Config.server_executable -and (Test-Path -LiteralPath $Config.server_executable)) { $Server=$Config.server_executable }
    }
    $Existing = Get-ChildItem (Join-Path $Instance 'mysql-server\*\bin\mysqld.exe') -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $Server -and $Existing) { $Server=$Existing.FullName }
    if (-not $Server -and (-not $Config -or $Config.server_executable)) {
        $Archive = Join-Path $Downloads 'mysql-8.4.13.1-winx64.zip'
        Fetch 'https://cdn.mysql.com/Downloads/MySQL-8.4/mysql-8.4.13.1-winx64.zip' $Archive 'D05E97A33B1BB0F49D88F09447BC3F9C'
        Write-Host 'Extracting the local MySQL server...'
        Expand-Archive -LiteralPath $Archive -DestinationPath (Join-Path $Instance 'mysql-server') -Force
        $Server = Join-Path $Instance 'mysql-server\mysql-8.4.13.1-winx64\bin\mysqld.exe'
    }
    if ($Server) { Verify-Signer $Server 'Oracle' }

    Write-Host '[4/5] Preparing the database and application...'
    $ServerArgument = if ($Server) { [string]$Server } else { '-' }
    $DatabaseSetup | & $Venv - $Root $ServerArgument 'setup'
    if ($LASTEXITCODE -ne 0) { throw 'Database setup failed. Existing data and passwords were not reset.' }

    Write-Host '[5/5] Preparing MySQL Workbench...'
    $WorkbenchIssue = $false
    try {
        $Workbench = Find-Workbench
        if (-not $Workbench) {
            $Msi = Join-Path $Downloads 'mysql-workbench-community-8.0.47-winx64.msi'
            Fetch 'https://cdn.mysql.com/Downloads/MySQLGUITools/mysql-workbench-community-8.0.47-winx64.msi' $Msi '1078F06DCAC442FBEF82BC5DBD6C2046'
            Verify-Signer $Msi 'Oracle'
            $Log = Join-Path $Instance 'workbench-install.log'
            # Use Oracle's normal install workflow, not an administrative /a extraction.
            Run-Installer "$env:SystemRoot\System32\msiexec.exe" ('/i "'+$Msi+'" /qn /norestart /L*v "'+$Log+'"') -Admin -Label 'MySQL Workbench' -Log $Log
            $Workbench = Find-Workbench
            if (-not $Workbench) { throw "Workbench was not found after installation. See $Log" }
        } else {
            Write-Host 'Using the existing MySQL Workbench installation.'
        }
    } catch {
        $WorkbenchIssue = $true
        Write-Warning $_.Exception.Message
        Write-Warning 'FinTrack and its MySQL database are ready. Only the optional Workbench viewer needs attention.'
    }
    Write-Host ''
    Write-Host 'FinTrack and MySQL are ready! Use Run FinTrack.bat.' -ForegroundColor Green
    if (-not $WorkbenchIssue) { Write-Host 'MySQL Workbench is available from Windows or the instance\workbench folder.' }
    Write-Host 'Database password: stored privately in instance/mysql.json (not printed).'
    if ($WorkbenchIssue) { exit 2 }
} catch {
    Write-Host ''
    Write-Host ('SETUP STOPPED: '+$_.Exception.Message) -ForegroundColor Red
    exit 1
} finally {
    Stop-Transcript | Out-Null
}

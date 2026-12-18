"""A private MySQL server for the scanner, from the portable MySQL in database/mysql.

    python -m scripts.local_mysql setup   # first time: create the data, database and user; writes .env
    python -m scripts.local_mysql start   # server.py also does this by itself
    python -m scripts.local_mysql stop

It listens on 127.0.0.1:3307 only, so it can't clash with another MySQL on 3306, and other
computers can't reach it. Passwords are random; the administrator (root) password is kept in
database/credentials.txt, the scanner's own in .env. Both files stay on this PC (git-ignored).
"""
import re
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote, urlsplit

ROOT = Path(__file__).resolve().parent.parent
HOME = ROOT / 'database'
MYSQL = HOME / 'mysql'
MYSQLD = MYSQL / 'bin' / 'mysqld.exe'
DATA = HOME / 'data'
INI = HOME / 'my.ini'
LOG = HOME / 'mysqld.log'
CREDENTIALS = HOME / 'credentials.txt'
HOST, PORT = '127.0.0.1', 3307
DATABASE, USER = 'plate_scanner', 'plates'


def available():
    return MYSQLD.exists() and INI.exists()


def manages(url):
    """Is this database URL the bundled server?"""
    try:
        parts = urlsplit(url)
        return available() and parts.hostname in (HOST, 'localhost') and parts.port == PORT
    except ValueError:
        return False


def running():
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((HOST, PORT)) == 0


def _command(*extra):
    # --defaults-file must come first
    return [str(MYSQLD), f'--defaults-file={INI}', f'--basedir={MYSQL}', f'--datadir={DATA}', *extra]


def start(timeout=60):
    """Start the server unless it already runs. It keeps running after server.py stops."""
    if running():
        return
    if not DATA.exists():
        raise RuntimeError('The bundled MySQL has no data yet. Run: python -m scripts.local_mysql setup')
    flags = subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    with open(LOG, 'ab') as log:
        subprocess.Popen(_command(f'--log-error={LOG}'), stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                         creationflags=flags, close_fds=True)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if running():
            return
        time.sleep(0.5)
    raise RuntimeError(f'MySQL did not start within {timeout} s. See {LOG}')


def root_password():
    match = re.search(r'^root_password=(.+)$', CREDENTIALS.read_text(), re.M) if CREDENTIALS.exists() else None
    return match.group(1).strip() if match else ''


def connect(password=None, database=None):
    import pymysql
    return pymysql.connect(host=HOST, port=PORT, user='root', password=root_password() if password is None else password,
                           database=database, autocommit=True)


def stop():
    if not running():
        return
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute('SHUTDOWN')
    for _ in range(60):
        if not running():
            return
        time.sleep(0.5)


def write_env(url):
    """Point DATABASE_URL in .env at the bundled server, keeping the other settings."""
    env = ROOT / '.env'
    text = env.read_text() if env.exists() else (ROOT / '.env.example').read_text()
    line = f'DATABASE_URL={url}'
    text = re.sub(r'^DATABASE_URL=.*$', line.replace('\\', '\\\\'), text, flags=re.M) if re.search(r'^DATABASE_URL=', text, re.M) \
        else f'{line}\n{text}'
    env.write_text(text)


def setup():
    """First run: initialise the data folder, then create the database and the scanner's user."""
    if not available():
        raise SystemExit(f'No portable MySQL in {MYSQL}. See README, "Database and sign-in".')
    if CREDENTIALS.exists():
        print('Already set up.')
        start()
        return
    if not DATA.exists():
        print('Creating the MySQL data folder (about a minute)...', flush=True)
        result = subprocess.run(_command('--initialize-insecure', '--console'), capture_output=True, text=True)
        if result.returncode:
            raise SystemExit(f'MySQL could not initialise:\n{result.stdout}\n{result.stderr}')
    # Until the passwords are set below, root has none (and only local connections are possible)
    start()
    root, app = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    with connect(password='') as connection, connection.cursor() as cursor:
        cursor.execute(f'CREATE DATABASE IF NOT EXISTS {DATABASE} CHARACTER SET utf8mb4')
        cursor.execute(f"CREATE USER IF NOT EXISTS '{USER}'@'127.0.0.1' IDENTIFIED BY %s", (app,))
        cursor.execute(f"CREATE USER IF NOT EXISTS '{USER}'@'localhost' IDENTIFIED BY %s", (app,))
        for host in ('127.0.0.1', 'localhost'):
            cursor.execute(f"GRANT ALL PRIVILEGES ON {DATABASE}.* TO '{USER}'@'{host}'")
        cursor.execute("ALTER USER 'root'@'localhost' IDENTIFIED BY %s", (root,))
    CREDENTIALS.write_text(f'# Administrator of the bundled MySQL (127.0.0.1:{PORT}). Keep private.\n'
                           f'root_password={root}\n')
    write_env(f'mysql+pymysql://{USER}:{quote(app, safe="")}@{HOST}:{PORT}/{DATABASE}')
    print(f'MySQL is ready on {HOST}:{PORT}, database {DATABASE}. .env now points to it.')


if __name__ == '__main__':
    action = sys.argv[1] if len(sys.argv) > 1 else 'setup'
    {'setup': setup, 'start': start, 'stop': stop}[action]()
    if action == 'start':
        print('MySQL is running.')

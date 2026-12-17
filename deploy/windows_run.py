from pathlib import Path
import os, secrets, subprocess, time, urllib.request, urllib.error, msvcrt, datetime, shutil
base = Path(__file__).parent
root = Path(r'D:\Projects\boredom')
py = base/'ssd/venv/Scripts/python.exe'
lock = (base/'run.lock').open('w')
msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
def config(file):
    return dict(line.split('=',1) for line in (base/file).read_text().splitlines() if line)
if not (base/'local.env').exists():
    (base/'local.env').write_text(''.join('BOREDOM_'+key+'_SECRET='+secrets.token_hex(32)+'\n' for key in ('API','SEED','IDENTITY')))
keys = config('local.env')
(base/'worker.env').write_text('API_SECRET='+keys['BOREDOM_API_SECRET']+'\n')
env = dict(os.environ, BOREDOM_HISTORY=str(base/'answers.db'), PYTHONUTF8='1', WRANGLER_SEND_METRICS='false', WRANGLER_HIDE_BANNER='true')
def start(name, cmd, cwd=root, extra=None):
    path = base/(name+'.log')
    if path.exists() and path.stat().st_size>4000000:
        path.replace(path.with_suffix('.old'))
    with path.open('ab') as log:
        return subprocess.Popen(cmd,cwd=cwd,env={**env,**(extra or {})},creationflags=subprocess.CREATE_NO_WINDOW,stdout=log,stderr=log,stdin=subprocess.DEVNULL)
def ready():
    try:
        urllib.request.urlopen('http://127.0.0.1:8787/v1/session',timeout=2).close()
    except urllib.error.HTTPError as e:
        return e.code==401
    except OSError:
        pass
def stopped(proc):
    return proc is None or proc.poll() is not None
import logging, threading, windows_watch as deploy
from logging.handlers import RotatingFileHandler
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
    handlers=[RotatingFileHandler(base/"deploy.log", maxBytes=1000000, backupCount=2)])
worker = bot = archive = None
last = None
slot = deploy.load()["slot"]
guard = threading.Lock()

def launch(folder):
    return start("bot", [py, "-m", "discord_bot"], base/folder,
        dict(keys, **config("discord.env"), BOREDOM_API_URL="http://127.0.0.1:8787",
             STATE_DIRECTORY=str(base/"recaps")))

def stop_bot():
    if not stopped(bot):
        deploy.run("taskkill.exe", "/PID", str(bot.pid), "/T", "/F")
        bot.wait(timeout=10)

def activate(folder):
    global bot, slot
    with guard:
        if not ready():
            raise OSError("Worker unavailable")
        stop_bot()
        try:
            bot = launch(folder)
            for _ in range(90):
                if stopped(bot):
                    break
                try:
                    with urllib.request.urlopen("http://127.0.0.1:8877/", timeout=2) as res:
                        if res.status == 200:
                            slot = folder
                            return
                except OSError:
                    pass
                time.sleep(0.5)
            raise RuntimeError("Activity failed startup check")
        except Exception:
            stop_bot()
            bot = launch(slot)
            logging.exception("Restoring %s", slot)
            raise

logging.info("Watching Boredom from %s", slot)
threading.Thread(target=deploy.watch, args=(activate,), daemon=True).start()
while True:
    if stopped(worker):
        worker = start("worker",[r"C:\Program Files\nodejs\node.exe",base/"ssd/worker/node_modules/wrangler/bin/wrangler.js","dev","--local","--ip","127.0.0.1","--port","8787","--persist-to",base/"live-state","--env-file",base/"worker.env","--log-level","warn","--show-interactive-dev-session=false"],base/"worker")
    with guard:
        if stopped(bot) and ready():
            bot = launch(slot)
    hour = int((time.time()-600)//3600)
    if last != hour and stopped(archive):
        archive = start("archive",[py,"-m","boredom.collect"],base/slot)
        last = hour
    time.sleep(3)

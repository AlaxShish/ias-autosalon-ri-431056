"""Run an isolated Compose demonstration or an unattended Grafana integration test."""
import os,secrets,subprocess,sys
from pathlib import Path
os.chdir(Path(__file__).resolve().parents[1])
test='--test' in sys.argv
env=dict(os.environ,IAS_GF_PASSWORD=secrets.token_urlsafe(27),IAS_SMOKE='1' if test else '0')
project='ias-'+secrets.token_hex(5)
def docker(*args,capture=False):
    return subprocess.run(['docker','compose','-p',project,*args],check=True,env=env,
                          stdout=subprocess.PIPE if capture else None).stdout
docker('config','--quiet')
try:
    if test:
        docker('up','--build','--attach','stand','--exit-code-from','stand')
        if b'IAS_SMOKE_PASS' not in docker('logs','stand',capture=True):
            raise RuntimeError('No success marker')
    else:
        docker('up','-d','--build')
        cid=docker('ps','-q','stand',capture=True).decode().strip()
        if not cid:raise RuntimeError('stand did not start')
        # attach receives stdin but excludes older output. Follow the startup log first.
        import time
        for _ in range(240):
            log=docker('logs','--no-log-prefix','stand',capture=True)
            if log.count(b'http://127.0.0.1:3316/')>=5:break
            if b'Traceback' in log:raise RuntimeError(log.decode(errors='replace')[-1000:])
            time.sleep(1)
        else:raise TimeoutError('Grafana initialization')
        sys.stdout.buffer.write(log);sys.stdout.buffer.flush()
        subprocess.run(['docker','attach',cid],check=True)
finally:
    docker('down')

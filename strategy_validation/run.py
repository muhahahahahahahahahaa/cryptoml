"""Run sequentially in the local research environment."""
import subprocess,sys,time
from .common import *
def run(scope):
    t=time.monotonic()
    for cmd in ['extract','sim','sim --verify','decay','performance','dashboard','verify']:
        module,*flags=cmd.split()
        print(scope,cmd,flush=True)
        subprocess.run([sys.executable,'-B','-u','-m','strategy_validation.'+module,'--scope',scope,*flags],check=True)
    finish(path(scope)[0],'pipeline',t)
if __name__=='__main__':launch(run)

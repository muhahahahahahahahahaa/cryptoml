"""Continue full validation once extraction and the verified pilot finish."""
from pathlib import Path
import subprocess,sys,time

if __name__ == '__main__':
    base=Path('data/ml/experiments/strategy_validation_v1')
    for marker in ['full/extract.json','pilot/published.json']:
        print('Waiting for',marker,flush=True)
        deadline=time.monotonic()+86400
        while not (base/marker).exists():
            if time.monotonic()>deadline:
                raise TimeoutError(marker)
            time.sleep(10)
    for cmd in ['sim','sim --verify','decay','performance','dashboard','verify']:
        module,*flags=cmd.split()
        print('full',cmd,flush=True)
        subprocess.run([sys.executable,'-B','-u','-m','strategy_validation.'+module,'--scope','full',*flags],check=True)

import time,subprocess,sys
from pathlib import Path
if __name__=='__main__':
    t=time.monotonic()
    while not Path('data/ml/experiments/exit_research_v2/full/replayed.json').exists():
        if time.monotonic()-t>7200:raise TimeoutError('replay')
        time.sleep(5)
    for task in ['reports','dashboard']:
        subprocess.run([sys.executable,'-B','-u','-m','research.combined.'+task],check=True)

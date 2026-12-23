from pathlib import Path
from .start import run
import time
if __name__=='__main__':
    run('research.exits.reports pilot')
    run('research.exits.verify pilot --publish')
    deadline=time.monotonic()+3600
    while not Path('data/ml/experiments/exit_research_v1/full/replayed.json').exists():
        if time.monotonic()>deadline:raise TimeoutError('replay')
        time.sleep(5)
    run('research.exits.reports full')
    run('research.exits.dashboard full')


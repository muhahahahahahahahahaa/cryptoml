from .engine import run
from .reports import publish

if __name__=='__main__':
    run('pilot','verify')
    run('full','resume')
    run('full','verify')
    publish()

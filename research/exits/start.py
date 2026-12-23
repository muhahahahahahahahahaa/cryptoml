import subprocess,sys
def run(args):
    subprocess.run([sys.executable,'-B','-u','-m',*args.split()],check=True)
if __name__=='__main__':
    run('unittest discover -s tests -p test_exit_research.py')
    run('research.exits.replay pilot')
    run('research.exits.replay full')

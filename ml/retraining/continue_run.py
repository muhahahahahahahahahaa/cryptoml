import sys,subprocess
if __name__=='__main__':
    for task in sys.argv[1:] or ['pilot','full','verify']:
        print(task,flush=True)
        subprocess.run([sys.executable,'-B','-u','-m','ml.retraining.run',task],check=True)

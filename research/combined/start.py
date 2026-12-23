import subprocess,sys
for task in ['unittest discover -s tests -p test_combined_exit.py','research.combined.run pilot','research.combined.run full']:
    print(task,flush=True)
    subprocess.run([sys.executable,'-B','-u','-m',*task.split()],check=True)

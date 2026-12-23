import psutil,time,threading,shutil
from .config import BASE

class Monitor:
    def __enter__(self):
        self.proc=psutil.Process()
        self.begin=time.perf_counter()
        self.cpu=self.proc.cpu_times()
        self.peak=self.proc.memory_info().rss
        self.stop=threading.Event()
        self.thread=threading.Thread(target=self.watch,daemon=True)
        self.thread.start()
        return self

    def watch(self):
        while not self.stop.wait(.25):
            self.peak=max(self.peak,self.proc.memory_info().rss)

    def __exit__(self,*args):
        self.stop.set()
        self.thread.join()
        c=self.proc.cpu_times()
        elapsed=time.perf_counter()-self.begin
        self.stats=dict(seconds=elapsed,peak_mib=self.peak/2**20,
             cpu_percent=100*(c.user+c.system-self.cpu.user-self.cpu.system)/elapsed,
             free_gib=shutil.disk_usage(BASE).free/2**30)

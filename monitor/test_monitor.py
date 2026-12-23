"""All write fixtures use a temporary directory. Never invoke a trainer."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import server as m


class MonitorTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.k = m.PLAN[0]
        meta = dict(lock=m.LOCK,barrier="atr-risk-16b-v1")
        self.sig = hashlib.sha256(json.dumps(meta,sort_keys=True).encode()).hexdigest()
        self.write("manifests/"+self.sig+".json",meta)
        self.monitor = m.Experiment(self.base)

    def write(self,key,data):
        path=self.base/key
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(data if isinstance(data,bytes) else json.dumps(data).encode())
        return path

    def publish(self):
        metric=dict(zip(("experiment_id","variant","fold_id","model_name"),self.k.split("/")))
        metric.update(train=100,validation=15,training_seconds=8,seconds=9,log_loss=1.2,
                      accuracy=.5,brier=.5,max_train_end=1,validation_start=2,min_validation=2,
                      max_validation_end=4,validation_end=5,train_hash="t",validation_hash="v")
        files={}
        for name,suffix in m.SUFFIX.items():
            p=self.write(name+"/"+self.k+suffix,metric if name=="metrics" else b"test")
            files[name]=hashlib.sha256(p.read_bytes()).hexdigest()
        return self.write("checkpoints/"+self.k+".json",dict(signature=self.sig,files=files))

    def test_plan(self):
        self.assertEqual(m.Counter(k.split("/")[0] for k in m.PLAN),
                         {"primary":220,"matched":160,"weighted":5})
        self.assertEqual(len(set(m.PLAN)),385)

    def test_missing(self):
        r=self.monitor.scan()
        self.assertEqual((len(r["done"]),r["invalid"]),(0,0))

    def test_partial_and_recovery(self):
        self.write("checkpoints/"+self.k+".json",b'{"signature":')
        self.assertEqual(self.monitor.scan()["invalid"],1)
        self.publish()
        self.assertIn(self.k,self.monitor.scan()["done"])

    def test_corrupt(self):
        self.publish()
        self.monitor.scan()
        self.write("models/"+self.k+".joblib",b"altered")
        self.assertEqual(self.monitor.scan()["invalid"],1)

    def test_failure_retry(self):
        self.write("logs/"+self.k+".json",{"error":"failed"})
        self.assertEqual(self.monitor.scan()["failed"],1)
        self.publish()
        self.assertEqual(self.monitor.scan()["failed"],0)

    def test_other(self):
        self.write("checkpoints/extra/a/b/c.json",{})
        r=self.monitor.scan()
        self.assertEqual(r["extra"]["other"],1)
        self.assertEqual(len(r["states"]),385)

    def test_stopped(self):
        self.publish()
        s=m.status({"status":"Stopped"},self.monitor.scan())
        self.assertIsNone(s["current"])
        self.assertEqual(s["last"],self.k)

    def test_running(self):
        self.publish()
        s=m.status({"status":"Running"},self.monitor.scan())
        self.assertEqual(s["current"],m.PLAN[1])

    def test_unknown(self):
        self.assertIsNone(m.status({"status":"Running"},{})["current"])
        self.assertIsNone(m.status({"status":"Unknown"},self.monitor.scan())["current"])

    def test_no_hardware(self):
        with patch.object(m,"psutil",None),patch.object(m.shutil,"which",return_value=None):
            r=m.Resources().sample()
            self.assertEqual(r["status"],"Unknown")
            self.assertIsNone(r["gpu"])

    def test_cache(self):
        self.publish()
        self.monitor.scan()
        with patch.object(m.hashlib,"file_digest",side_effect=AssertionError):
            self.assertEqual(len(self.monitor.scan()["done"]),1)

    def test_real_snapshot(self):
        if not m.BASE.exists():
            self.skipTest("No local experiment")
        result=m.Experiment().scan()
        self.assertTrue(result["done"])
        self.assertFalse(set(result["done"]) & m.PILOT)
        self.assertTrue(set(result["done"])<=set(m.PLAN))

if __name__=="__main__":
    unittest.main()

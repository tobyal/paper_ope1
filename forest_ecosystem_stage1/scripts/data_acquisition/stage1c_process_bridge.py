"""Out-of-process HTTP bridge: GDAL cannot starve its Python server of the GIL."""
import hashlib,json,os,subprocess,sys,threading,uuid
from pathlib import Path

class RemoteMetric(dict):
    def __init__(self,bridge,key):super().__init__();self.bridge=bridge;self.key=key
    def refresh(self):
        values=self.bridge.command({'action':'metrics','key':self.key});super().clear();super().update(values)
    def get(self,key,default=None):self.refresh();return super().get(key,default)
    def items(self):self.refresh();return super().items()
    def __getitem__(self,key):self.refresh();return super().__getitem__(key)

class ProcessRangeBridge:
    def __init__(self):
        self.lock=threading.Lock();self.closed=False
        worker=Path(__file__).with_name('stage1c_http_bridge_worker.py')
        self.process=subprocess.Popen([sys.executable,'-u',str(worker)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,bufsize=1)
        line=self.process.stdout.readline()
        if not line:raise RuntimeError('Isolated HTTP bridge failed to start')
        self.port=json.loads(line)['port']
    def command(self,value):
        with self.lock:
            self.process.stdin.write(json.dumps(value)+'\n');self.process.stdin.flush();line=self.process.stdout.readline()
            if not line:raise RuntimeError('Isolated native bridge exited unexpectedly')
            result=json.loads(line)
            if 'bridge_error' in result:raise RuntimeError(result['bridge_error'])
            return result
    def add(self,href):
        key='/'+uuid.uuid4().hex+'.tif';self.command({'action':'add','key':key,'href':href})
        return f'http://127.0.0.1:{self.port}'+key,RemoteMetric(self,key)
    def close(self):
        if self.closed:return
        self.closed=True
        try:
            self.process.stdin.close();self.process.wait(timeout=20)
        except (BrokenPipeError,subprocess.TimeoutExpired):
            self.process.terminate()
            try:self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:self.process.kill();self.process.wait()
        finally:self.process.stdout.close()

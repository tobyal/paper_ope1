"""Private child process; stdout is a JSON control channel, never signed URLs."""
import json,sys,threading,time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from common import hash_file,safe_error
from stage1c_stream import fetch_range

def range_succeeded(record,requested):
    if record['unresolved_errors'].pop(requested,None) is not None:record['recovered_range_failures']+=1
    record.pop('error',None)
    if record['unresolved_errors']:record['error']=next(iter(record['unresolved_errors'].values()))

def range_failed(record,requested,exc):
    record['unresolved_errors'][requested]=safe_error(exc);record['error']=safe_error(exc);record['failed_range_attempts']+=1

def main():
    routes={};lock=threading.Lock()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def setup(self):super().setup();self.connection.settimeout(15)
        def do_HEAD(self):self.transfer(True)
        def do_GET(self):self.transfer(False)
        def transfer(self,head):
            record=routes.get(self.path)
            if record is None:self.send_error(404);return
            with lock:record['active_requests']+=1
            try:
                requested='bytes=0-0' if head else self.headers.get('Range')
                if not requested:raise ValueError('Non-range native source request refused')
                body,headers,total=fetch_range(record['href'],requested)
                with lock:
                    range_succeeded(record,requested)
                    record['network_payload_bytes']+=len(body);record['range_requests']+=1
                    record['source_etag']=headers.get('ETag');record['source_full_bytes']=total
                    route=headers.get('X-Forest-Network-Route','unknown');record['network_route_requests'][route]=record['network_route_requests'].get(route,0)+1
                try:
                    self.send_response(200 if head else 206);self.send_header('Content-Length',str(total if head else len(body)))
                    self.send_header('Content-Type','image/tiff');self.send_header('Accept-Ranges','bytes')
                    if not head:self.send_header('Content-Range',headers['Content-Range'])
                    self.end_headers()
                    if not head:self.wfile.write(body)
                except (BrokenPipeError,ConnectionResetError,TimeoutError):
                    with lock:record['local_client_cancelled_responses']+=1
            except Exception as exc:
                with lock:range_failed(record,requested,exc)
                try:self.send_error(502,'Native source range failed')
                except (BrokenPipeError,ConnectionResetError,TimeoutError):pass
            finally:
                with lock:record['active_requests']-=1
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    print(json.dumps({'port':server.server_port}),flush=True)
    components={p.name:hash_file(p) for p in [Path(__file__),Path(__file__).with_name('stage1c_process_bridge.py'),Path(__file__).with_name('stage1c_stream.py')]}
    try:
        for line in sys.stdin:
            command=json.loads(line);action=command['action']
            if action=='add':
                with lock:routes[command['key']]={'href':command['href'],'network_payload_bytes':0,'range_requests':0,'active_requests':0,
                     'local_client_cancelled_responses':0,'network_route_requests':{},'transport_component_sha256':components,'isolated_HTTP_process':True,
                     'unresolved_errors':{},'recovered_range_failures':0,'failed_range_attempts':0}
                result={'ok':True}
            elif action=='metrics':
                key=command['key'];deadline=time.monotonic()+70
                while routes[key]['active_requests'] and time.monotonic()<deadline:time.sleep(.02)
                with lock:result={k:v for k,v in routes[key].items() if k!='href'}
            else:result={'bridge_error':'Unknown private bridge command'}
            print(json.dumps(result),flush=True)
    finally:server.shutdown();server.server_close()

if __name__=='__main__':main()

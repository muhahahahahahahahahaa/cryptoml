import time,json,urllib.request
from websockets.sync.client import connect
def get(k):
    with urllib.request.urlopen('http://127.0.0.1:18761/api/'+k,timeout=6) as f:return json.load(f)['data']
for i in range(85):
    try:
        st=get('live/status')
        if st.get('connected') and len(get('live/markets'))==7:break
    except OSError:pass
    time.sleep(2)
for path in 'live/status live/markets live/features/BTCUSDT ai/models ai/predictions ai/recommendations ai/recommendations/BTCUSDT paper/accounts paper/accounts/1 paper/positions paper/trades paper/equity paper/performance paper/rejections paper/health'.split():
    x=get(path);print(path,len(x))
with connect('ws://127.0.0.1:18761/api/paper/ws') as ws:
    print('ws',list(json.loads(ws.recv(timeout=5))['data']))
for i in range(6):
    x=get('live/status')
    print({k:v for k,v in x.items() if k not in ['progress','thresholds']})
    print({k:(x['heartbeat']-v.get('received',0),x['heartbeat']+x['offset_ms']-v.get('event_time',0)) for k,v in get('live/markets').items()})
    time.sleep(5)

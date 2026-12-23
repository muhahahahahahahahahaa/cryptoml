"""Only public GET endpoints. No account endpoints or credentials."""
import time
import threading
from email.utils import parsedate_to_datetime
import httpx
from collectors.futures_config import API,KINDS,MINUTE,DAY,PRICES,now,ROOT,save,load

METRIC_API = dict(open_interest="openInterestHist",global_accounts="globalLongShortAccountRatio",
                  top_accounts="topLongShortAccountRatio",top_positions="topLongShortPositionRatio",
                  taker_ratio="takerlongshortRatio")


class Failure(Exception):
    def __init__(self,status,detail):
        self.status = status
        super().__init__(str(detail)[:350])


def delay(value):
    try:
        return max(1,int(value))
    except (ValueError,TypeError):
        try:
            return max(1,parsedate_to_datetime(value).timestamp()-time.time())
        except (ValueError,TypeError):
            return 120


class Public:
    def __init__(self):
        self.client = httpx.Client(timeout=httpx.Timeout(45,connect=12),follow_redirects=False)
        self.lock = threading.Lock()
        self.next = 0.
        self.cooldown = ROOT/"checkpoints"/"retry.json"
        self.blocked = load(self.cooldown)["until"] if self.cooldown.exists() else 0
        self.weight = 2400
        self.failures = 0

    def close(self):
        self.client.close()

    def get(self,url,**params):
        api = url.startswith(API+"/")
        for attempt in range(5):
            with self.lock:
                if self.failures>=8:
                    raise Failure('network_outage','Retry budget exhausted. Resume later.')
                if self.blocked>time.time():
                    raise Failure("rate_limited",self.blocked)
                if api:
                    time.sleep(max(0.,self.next-time.monotonic()))
                    self.next = time.monotonic()+max(.72,600/self.weight)
            try:
                response = self.client.get(url,params=params)
                code = response.status_code
                if code in (429,418):
                    wait = max(delay(response.headers.get("Retry-After")),3600 if code==418 else 60)
                    with self.lock:
                        self.blocked = max(self.blocked,time.time()+wait)
                        save(self.cooldown,dict(until=self.blocked))
                    raise Failure("rate_limited",f"{code} retry after {wait}s")
                if code==404:
                    raise Failure("unavailable_archive",url)
                if code in (401,403,451):
                    raise Failure("access_restricted",code)
                if code==200:
                    self.failures = 0
                    if api and int(response.headers.get("X-MBX-USED-WEIGHT-1M","0"))>=self.weight*.8:
                        self.next = time.monotonic()+61
                    return response
                if code<500:
                    raise Failure("request_rejected",response.text)
                error = str(code)
            except httpx.TransportError as exc:
                error = str(exc)
            if attempt<4:
                time.sleep(2**attempt)
        with self.lock:
            self.failures += 1
        raise Failure("network_failure",error)

    def api(self,path,**params):
        r = self.get(API+path,**params)
        try:
            return r.json()
        except ValueError as exc:
            raise Failure("invalid_schema",path) from exc


def pages(client,kind,symbol,start,stop):
    """Bound time ranges even if server returns the most recent limit rows."""
    metric = kind in METRIC_API
    step = MINUTE*5 if metric else MINUTE
    cap = 200 if kind=="funding" else 499
    if metric:
        start = max(start,now()-29*DAY)
    path = "/futures/data/"+METRIC_API[kind] if metric else "/fapi/v1/"+KINDS[kind]
    args = {"pair" if kind=="index_price" else "symbol":symbol}
    if metric:
        args["period"] = "5m"
    elif kind in PRICES:
        args["interval"] = "1m"
    while start<stop:
        end = min(stop,start+(7*DAY if kind=="funding" else cap*step))
        params = dict(args,startTime=int(start),endTime=int(end-1),limit=cap)
        rows = client.api(path,**params)
        if not isinstance(rows,list):
            raise Failure("invalid_schema",path)
        for row in rows:
            if isinstance(row,dict) and row.get("symbol",symbol)!=symbol:
                raise Failure("invalid_schema","wrong contract")
        yield str(httpx.URL(API+path,params=params)),rows
        if len(rows)==cap and kind=="funding":
            last = int(rows[-1]["fundingTime"])
            if not start<=last<end:
                raise Failure("invalid_schema","pagination")
            end = last+1
        start = end


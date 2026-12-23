from .market import *
async def probe():
    async with httpx.AsyncClient(timeout=7) as c:
        for i in range(3):
            for host in ['api.binance.com','data-api.binance.vision']:
                try:
                    a=now();r=await c.get('https://'+host+'/api/v3/time',headers={'Cache-Control':'no-cache'})
                    b=now();t=r.json()['serverTime']
                    print(host,b-a,t,t-(a+b)//2,r.headers.get('date'),flush=True)
                except Exception as e:print(str(e))
            await asyncio.sleep(1)
if __name__=='__main__':asyncio.run(probe())

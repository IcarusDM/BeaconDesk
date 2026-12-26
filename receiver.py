"""Loopback-only Pixel receiver and two-radio measurement sessions."""
import json
import math
import statistics
import time
from collections import deque

from aiohttp import web


class Receiver:
    def __init__(self, secret):
        self.secret = secret
        self.radios=None
        self.fixed=False
        self.path=deque(maxlen=18)
        self.next_fix=0
        self.last_phone = 0
        self.target = ""
        self.address = ""
        self.message = "Waiting for Pixel"
        self.samples = {side: deque(maxlen=120) for side in ("pc", "phone")}
        self.session = 0
        self.library = None
        self.saved = None
        self.results = []
        self.baseline = 10
        self.capture = None
        self.status = "Select one Bluetooth LE transmitter visible to both receivers."

    def select(self, key, address):
        self.set_fixed(False)
        self.session += 1
        self.target = key
        self.address = address.upper()
        self.results.clear()
        self.saved = self.library.db.execute("SELECT stamp,results FROM trials WHERE device=?",(key,)).fetchone() if key else None
        self.capture = None
        for readings in self.samples.values():
            readings.clear()
        self.status = "Waiting for both receivers." if key else "Test stopped."

    def restore(self,key):
        if not self.saved or key!=self.target or self.results or self.capture:
            raise web.HTTPConflict(text="Choose the same transmitter to restore its measurements.")
        self.set_fixed(False)
        self.results=json.loads(self.saved[1])
        self.baseline=self.results[0]["gap"]
        self.status="Restored measurements. Confirm the original receiver positions before use."

    def reading(self, side, level):
        now = time.monotonic()
        series = self.samples[side]
        if not series or now-series[-1][0]>=0.45:
            series.append((now,level))

    async def phone(self, request):
        if request.headers.get("X-Receiver") != self.secret:
            raise web.HTTPForbidden()
        p = await request.json()
        ack=self.library.ingest(p.get("points",[]))
        if self.radios and isinstance(p.get("radio"),dict):
            self.radios.ingest(p["radio"])
            if p["radio"].get("motion")!="Still" or time.monotonic()-self.last_phone>6:
                self.set_fixed(False)
        self.last_phone = time.monotonic()
        self.message = str(p.get("status","Connected"))[:90]
        if self.address and p.get("session")==self.session and p.get("mac")==self.address:
            value = p.get("rssi")
            if type(value) is int and -127 < value < 0:
                self.reading("phone",value)
                self.library.record(self.target,source="Pixel BLE",signal=value)
        return web.json_response(dict(ack=ack,session=self.session,mac=self.address),
                                 headers={"Cache-Control":"no-store"})

    def start(self, payload):
        if not self.target or self.capture:
            raise web.HTTPConflict(text="Select a transmitter and finish the current sample first.")
        try:
            values = [float(payload[k]) for k in ("gap","pc","phone")]
        except (TypeError,ValueError,KeyError):
            raise web.HTTPBadRequest(text="Supply all three distances.")
        if not all(1 <= x <= 150 for x in values):
            raise web.HTTPBadRequest(text="Distances must be between 1 and 150 feet.")
        gap, pc, phone = values
        if abs(pc-phone)>gap+.1 or pc+phone<gap-.1:
            raise web.HTTPBadRequest(text="Check the three distances. They must form a triangle or a straight line.")
        if payload.get("training") and self.results:
            raise web.HTTPConflict(text="Start a new session before recalibrating.")
        if self.results and self.results[0]["gap"] != gap:
            raise web.HTTPConflict(text="End the session before changing receiver spacing.")
        self.baseline = gap
        self.capture = dict(start=time.monotonic(),pc=pc,phone=phone,
                            training=bool(payload.get("training")))
        self.status = "Collecting readings"

    def finish(self, now):
        test = self.capture
        self.capture = None
        record = {"training":test["training"],"gap":self.baseline}
        for side, series in self.samples.items():
            samples = [(t,v) for t,v in series if test["start"]<=t<=test["start"]+30]
            if len(samples)<6 or samples[-1][0]-samples[0][0]<15:
                self.status = "Too few readings from "+side+". Repeat with a steady advertiser."
                return
            level = statistics.median(v for _,v in samples)
            actual = test[side]
            record[side] = dict(level=level,actual=actual,count=len(samples))
            if not test["training"]:
                reference = self.results[0][side]["reference"] if self.results else -59
                feet = 3.28084*10**((reference-level)/27)
                record[side].update(estimate=round(feet,2),error=round(abs(feet-actual),2))
            else:
                record[side]["reference"] = level+27*math.log10(actual/3.28084)
        self.path.clear()
        record["stamp"]=time.time()
        self.library.db.execute("INSERT OR REPLACE INTO trials VALUES(?,?,?)",
                                (self.target,record["stamp"],json.dumps(self.results+[record])))
        self.library.record(self.target,source="Measurement",**record)
        self.results.append(record)
        self.status = "References saved. Move the transmitter and run a test." if test["training"] else "Test complete."

    def set_fixed(self, flag):
        if flag and not self.target:
            raise web.HTTPConflict(text="Select your test transmitter first.")
        if flag and self.radios and self.radios.snapshot()["motion"]!="Still":
            raise web.HTTPConflict(text="Set the Pixel down and wait for Still.")
        self.anchor=time.time()
        self.fixed=flag
        self.path.clear()
        self.next_fix=0

    def estimate(self,now,rows):
        result=dict(fixed=self.fixed,points=[],quality="Waiting",state="Gathering readings")
        if not self.target:
            result["state"]="Choose your test transmitter"
            return result
        motion=self.radios.snapshot()["motion"] if self.radios else "Unknown"
        if motion!="Still" or now-self.last_phone>6:
            self.fixed=False
            self.path.clear()
            result.update(fixed=False,state="Pixel moved · reset the baseline" if motion=="Moving" else "Waiting for a stationary Pixel")
            return result
        if not self.fixed:
            result["state"]="Confirm fixed positions"
            return result
        if not self.results or not self.results[0]["training"]:
            result["state"]="Calibrate at measured distances"
            return result
        if self.capture:
            result["state"]="Capturing reference readings"
            return result
        if any(v.get("feet") is None or v["count"]<4 for v in rows.values()):
            result["state"]="Not enough fresh readings"
            return result
        a,b,g=rows["pc"]["feet"],rows["phone"]["feet"],self.baseline
        if abs(a-b)>g or a+b<g:
            result["state"]="Ranges disagree"
            return result
        x=(a*a-b*b+g*g)/(2*g)
        y=math.sqrt(max(0,a*a-x*x))
        strength=[rows[side]["level"] for side in ("pc","phone")]
        spread=max(statistics.median(abs(rssi-statistics.median([z for ts,z in samples if now-ts<=10])) for t,rssi in samples if now-t<=10) for samples in self.samples.values())
        if spread>6 or min(a,b)<0.5 or max(a,b)>g*4 or y<0.1:
            result["state"]="Signal too noisy or poor geometry"
            return result
        if self.path and now-self.path[-1][0]>6:self.path.clear()
        latest=min(s[-1][0] for s in self.samples.values())
        if latest>=self.next_fix and now-latest<=3:
            self.path.append((latest,x,y,*strength))
            self.library.position(self.target,self.anchor,x,y,g,pc=strength[0],phone=strength[1],spread=spread)
            self.next_fix=latest+2
        points=[v for v in self.path if now-v[0]<36]
        result.update(quality="Low" if spread>3 or y<g*.12 else "Moderate",
                      state="No clear motion",points=[v[:3] for v in points])
        if len(points)<6:return result
        old=points[-6:-3]
        new=points[-3:]
        def med(chunk,index):
            return statistics.median(v[index] for v in chunk)
        dx,dy=[med(new,i)-med(old,i) for i in (1,2)]
        change=[abs(med(new,i)-med(old,i)) for i in (3,4)]
        step=math.hypot(dx,dy)
        dt=med(new,0)-med(old,0)
        if dt>=5 and step>max(3,g*.22) and max(change)>=8 and min(change)>=3 and spread<=4:
            result.update(state="Possible movement",vector=[dx,dy],pace=round(step/dt,1))
        return result

    def snapshot(self):
        now = time.monotonic()
        if self.capture and now-self.capture["start"]>=30:
            self.finish(now)
        rows = {}
        for side, series in self.samples.items():
            fresh = [v for t,v in series if now-t<=10]
            if series and now-series[-1][0]>5:
                fresh=[]
            row = dict(count=len(fresh),level=statistics.median(fresh) if fresh else None)
            if len(fresh)>=3:
                ref=self.results[0][side]["reference"] if self.results else -59
                row["feet"]=round(3.28084*10**((ref-row["level"])/27),1)
            rows[side]=row
        return dict(position=self.estimate(now,rows),connected=0 < self.last_phone and now-self.last_phone<6,
                    message=self.message,target=self.target,status=self.status,
                    remaining=max(0,math.ceil(30-now+self.capture["start"])) if self.capture else 0,
                    saved=self.saved[0] if self.saved else None,results=self.results,gap=self.baseline,**rows)

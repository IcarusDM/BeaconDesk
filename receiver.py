"""Loopback-only Pixel receiver and two-radio measurement sessions."""
import hashlib
import hmac
import json
import re
import secrets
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
        self.home=None  # the PC position placed on the map
        self.place=None  # saves a position the phone measured beside the PC
        self.path=deque(maxlen=18)
        self.next_fix=0
        self.last_phone = 0
        self.target = ""
        self.address = ""
        self.message = "Waiting for Pixel"
        self.samples = {side: deque(maxlen=120) for side in ("pc", "phone")}
        self.session = secrets.randbelow(2**30)
        self.library = None
        self.saved = None
        self.results = []
        self.baseline = 10
        self.capture = None
        self.status = "Select one Bluetooth LE transmitter visible to both receivers."

    def select(self, key, address):
        self.set_fixed(False)
        self.session += 1
        self.selection=secrets.token_hex(12)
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

    def proof(self, *parts):
        return hmac.new(self.secret.encode(),b"\n".join(parts),hashlib.sha256).hexdigest()

    def nonce(self, request):
        # A damaged key file must not become a guessable or empty key.
        if not re.fullmatch("[a-f0-9]{48}",self.secret):
            raise web.HTTPForbidden()
        value=request.headers.get("X-Nonce","")
        return value.encode() if re.fullmatch("[a-f0-9]{32}",value) else None

    async def hello(self, request):
        # The phone checks this before it sends anything.
        nonce=self.nonce(request)
        if not nonce:
            raise web.HTTPForbidden()
        return web.Response(headers={"X-Proof":self.proof(b"hello",nonce),"Cache-Control":"no-store"})

    async def phone(self, request):
        nonce=self.nonce(request)
        body=await request.read()
        if nonce:
            expected,given=self.proof(b"phone",nonce,body),request.headers.get("X-Auth","")
        else:
            # Phone builds up to 1.6 send the key itself. Remove once none are installed.
            expected,given=self.secret,request.headers.get("X-Receiver","")
        if not hmac.compare_digest(expected.encode(),given.encode("utf-8","replace")):
            raise web.HTTPForbidden()
        try:
            p = json.loads(body)
        except (ValueError, RecursionError):
            raise web.HTTPBadRequest()
        if not isinstance(p,dict):
            raise web.HTTPBadRequest()
        conflicts=[] if p.get("holdConflicts") is True else None
        ack=self.library.ingest(p.get("points",[]),conflicts=conflicts)
        if self.radios and isinstance(p.get("radio"),dict):
            self.radios.ingest(p["radio"])
            if p["radio"].get("motion")!="Still" or time.monotonic()-self.last_phone>6:
                self.set_fixed(False)
        self.last_phone = time.monotonic()
        self.message = str(p.get("status","Connected"))[:90]
        if self.address and p.get("session")==self.session and p.get("mac")==self.address:
            value = p.get("rssi")
            if type(value) is int and -127 < value <= 20:
                observed=p.get("sampleTime")
                tick=p.get("sampleNanos")
                if type(observed) is not int or not 0<observed<2**53 or not isinstance(tick,str) or not tick.isdigit():
                    observed=tick=None
                sample_id=f"ble/{self.selection}/{tick}" if tick else None
                if self.library.record(self.target,observed=observed/1000 if observed else None,sample_id=sample_id,
                                       source="Pixel BLE",signal=value,selection=self.selection,
                                       elapsedNanos=tick,received=time.time()):
                    self.reading("phone",value)
        answer=dict(ack=ack,held=conflicts or [],session=self.session,mac=self.address)
        # Only a phone that proved the key may move the PC or learn where it is.
        if nonce and self.place and isinstance(p.get("server"),dict):
            answer["placed"]=self.place(p["server"])
        if nonce and self.home and self.home.get("accuracy",0)<=35:
            answer["home"]=[self.home["lat"],self.home["lon"]]
        reply=json.dumps(answer).encode()
        headers={"Cache-Control":"no-store"}
        if nonce:
            headers["X-Proof"]=self.proof(b"reply",nonce,reply)
        return web.Response(body=reply,content_type="application/json",headers=headers)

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
        with self.library.transaction():
            self.library.db.execute("INSERT OR REPLACE INTO trials VALUES(?,?,?)",
                                    (self.target,record["stamp"],json.dumps(self.results+[record])))
            self.library.record(self.target,observed=record["stamp"],source="Measurement",
                                selection=self.selection,**record)
        self.anchor=time.time()
        self.results.append(record)
        self.status = "References saved. Move the transmitter and run a test." if test["training"] else "Test complete."

    def set_fixed(self, flag):
        if flag and not self.target:
            raise web.HTTPConflict(text="Select your test transmitter first.")
        if flag and self.radios and self.radios.snapshot()["motion"]!="Still":
            raise web.HTTPConflict(text="Set the Pixel down and wait for Still.")
        if flag:
            self.anchor=time.time()
            for series in self.samples.values():
                series.clear()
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
            self.library.position(self.target,self.anchor,x,y,g,pc=strength[0],phone=strength[1],spread=spread,selection=self.selection,
                                  calibration=self.results[0].get("stamp"),pcFeet=a,phoneFeet=b)
            self.next_fix=latest+2
        points=[v for v in self.path if now-v[0]<36]
        result.update(quality="Low" if spread>3 or y<g*.12 else "Moderate",
                      state="No clear motion",points=[v[:3] for v in points])
        # Signal variability is not a positional error bound. Keep both mirrored paths.
        result["state"]="Two possible paths"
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

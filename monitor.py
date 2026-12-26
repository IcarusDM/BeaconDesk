import asyncio, os, time, json, hashlib, secrets, sqlite3, webbrowser
from pathlib import Path
from aiohttp import web, ClientSession
from bleak import BleakScanner
import identity
import gateway
import airwaves
import radar
import hmac
import struct
from receiver import Receiver
import math
import re
from library import Library

root=Path(os.environ["LOCALAPPDATA"])/"BeaconDesk"
root.mkdir(exist_ok=True)
db=sqlite3.connect(root/"history.db", isolation_level=None, timeout=10)
db.execute("PRAGMA journal_mode=WAL")
db.execute("PRAGMA synchronous=FULL")
library=Library(db,root)
sky=radar.Radar(root/"history.db")
db.executescript("""
CREATE TABLE IF NOT EXISTS events(t INTEGER,id TEXT,event TEXT,rssi INTEGER);
CREATE TABLE IF NOT EXISTS config(data TEXT);
""")
row=db.execute("select data from config where rowid=1").fetchone()
cfg=json.loads(row[0]) if row else dict(topic=secrets.token_hex(20),salt=secrets.token_hex(),limit=-65,on=False,known={})
def save():
    db.execute("insert or replace into config(rowid,data) values(1,?)",(json.dumps(cfg),))
cfg.setdefault("lanAlerts",False)
save()
from presence import Track

db.execute("CREATE TABLE IF NOT EXISTS visits(id TEXT PRIMARY KEY, first INTEGER, last INTEGER, visits INTEGER, name TEXT, source TEXT, duration INTEGER)")
tracks = {}
startup = time.time()
baseline = set()
initial_poll = True
cfg.setdefault("ranges", {})
cfg.setdefault("aliases", {})
cfg.setdefault("verified", [])
cfg["known"] = {k:v for k,v in cfg["known"].items() if v.strip() and (k in cfg["verified"] or k in {
    r[0] for r in db.execute("SELECT DISTINCT id FROM events WHERE event LIKE 'Wi-Fi %' OR event='Network reachable'")})}
cfg["verified"]=list(cfg["known"])
save()


def checkpoint(k, track, device):
    if track.last is None:
        return
    first = track.previous["first"] if track.previous else track.start
    db.execute("INSERT OR REPLACE INTO visits VALUES(?,?,?,?,?,?,?)",
               (k, int(first), int(track.last), track.visits, device.get("name",""),
                device.get("link","BLE"), int(track.last-track.start)))


def observe(k, device, value, lan=False):
    if k not in tracks:
        prev = db.execute("SELECT first,visits FROM visits WHERE id=? AND last>=?",
                          (k, time.time()-604800)).fetchone()
        if not prev:
            earlier = db.execute("SELECT min(t) FROM events WHERE id=? AND event IN ('Detected','Wi-Fi joined','Network reachable') AND t>=?", (k,time.time()-604800)).fetchone()[0]
            if earlier and earlier < startup:
                prev = (earlier, 1)
        tracks[k] = Track(dict(first=prev[0], visits=prev[1]) if prev else None)
    track = tracks[k]
    track.sample(time.time(), value, None if lan else cfg["limit"])
    if lan or track.count == 1 or int(track.last) != getattr(track,"saved_second",None):
        track.saved_second=int(track.last)
        checkpoint(k, track, device)
    return track


def details(k, device):
    row = identity.describe(k, device, cfg["known"])
    row["alias"] = cfg["aliases"].get(k,"")
    if k in tracks:
        band = device.get("band","BLE")
        calibration = cfg["ranges"].get(k,{}).get(band)
        reference = calibration if calibration is not None else (-45 if band=="5 GHz" else -42 if band!="BLE" else -59)
        row.update(tracks[k].summary(time.time(), reference, calibration is not None, "link" in device))
        if device.get("state") == "Checking" or (device.get("link") and "unavailable" in network.lower() and "names" not in network.lower()):
            row.update(feet=None, trend="Checking", fresh=False)
        if not device.get("link") and row["age"]>12:
            row["near"]=False
        if k in baseline or not device.get("link") and row["age"]>12:
            row["fresh"]=False
        if k not in cfg["known"] and row["duration"]>=300 and row["age"]<75:
            row["score"]=min(100,row["score"]+10)
            row["reasons"].append("Observed for five minutes +10")
        if k not in cfg["known"] and row["fresh"]:
            row["score"]=min(100,row["score"]+10)
            row["reasons"].append("First appearance +10")
    return row


def handle_device(p):
    k = p.get("trust")
    if k and wifi.get(k,{}).get("state") in ("Connected","Wired"):
        label = str(p.get("label","")).strip()[:50]
        if label:
            cfg["known"][k] = label
            if k not in cfg["verified"]:
                cfg["verified"].append(k)
    k = p.get("nickname")
    if k in wifi or k in devices:
        cfg["aliases"][k] = str(p.get("label","")).strip()[:50]
    k = p.get("calibrate")
    if k in tracks:
        row = details(k, wifi.get(k) or devices[k])
        band = row.get("band","BLE")
        if p.get("reset"):
            cfg["ranges"].get(k,{}).pop(band,None)
        elif row.get("feet") and 1 <= float(p["feet"]) <= 100:
            ref = row["level"] + 27*math.log10(float(p["feet"])/3.28084)
            cfg["ranges"].setdefault(k,{})[band] = ref

devices={}
wifi={}
network="Reading gateway…"
router_watch = gateway.Presence()
nearby = None

def network_id(mac):
    address = mac.upper().replace(":", "-")
    return hashlib.sha256((cfg["salt"]+"wifi"+address).encode()).hexdigest()[:10]


def update_clients(directory, clients):
    global initial_poll
    online = {mac for mac, row in clients.items() if row["online"]}
    joined, left = router_watch.update(online)
    found = {}
    for mac in directory.keys() | clients.keys() | router_watch.current:
        k = network_id(mac)
        row = dict(directory.get(mac, {}))
        row.setdefault("name", wifi.get(k, {}).get("name", ""))
        row.setdefault("ip", wifi.get(k, {}).get("ip", ""))
        row["mac"] = mac
        if mac in clients or mac in router_watch.current:
            client = clients.get(mac, {})
            if client.get("ip"):
                row["ip"] = client["ip"]
            row.update(link="Wi-Fi", state="Checking" if mac in router_watch.missing else
                       "Connected" if mac in online else "Offline")
            for field in ("band", "signal", "drops", "deauth"):
                row[field] = client.get(field, "")
        elif row.get("link") == "Wired":
            row["state"] = "Wired" if row["online"] else "Offline"
        else:
            row["state"] = "Unconfirmed" if row.get("online") else "Offline"
        found[k] = row

    for group, action in ((joined, "joined"), (left, "left")):
        unknown = []
        for mac in group:
            k = network_id(mac)
            if k not in found and k in wifi:
                found[k] = dict(wifi[k], state="Offline")
            db.execute("insert into events values(?,?,?,NULL)", (int(time.time()), k, "Wi-Fi " + action))
            if k not in cfg["known"]:
                unknown.append(k[-4:])
        if unknown and cfg["lanAlerts"]:
            subject = "device" if len(unknown) == 1 else "devices"
            message = f"BeaconDesk: {len(unknown)} unknown {subject} {action} Wi-Fi. Ref " + ", ".join(unknown)
            asyncio.create_task(push(message))
    for k, row in found.items():
        if initial_poll or row["state"]=="Offline":
            baseline.add(k)
        if row["state"] in ("Connected","Wired"):
            signal = str(row.get("signal",""))
            value = int(signal) if re.fullmatch(r"-[0-9]{1,3}",signal) and -127<int(signal)<0 else None
            if k in tracks and row.get("band") != wifi.get(k,{}).get("band"):
                tracks[k].samples.clear()
            library.record(k,source=row.get("link","LAN"),signal=value,band=row.get("band"),state=row["state"],name=row.get("name"))
            observe(k, row, value, True)
        elif row["state"] in ("Offline","Unconfirmed"):
            tracks.pop(k,None)
    initial_poll = False
    wifi.clear()
    wifi.update(found)


async def read_gateway(session, page, parse):
    async with session.get(gateway.BASE + page + ".ha", timeout=28, allow_redirects=False) as response:
        if response.status != 200:
            raise ValueError("Gateway unavailable")
        return parse(await response.text(errors="replace"))


async def neighbors():
    global network
    directory = {}
    refresh = 0
    async with ClientSession() as session:
        while True:
            if time.monotonic() >= refresh:
                try:
                    directory = await read_gateway(session, "devices", gateway.directory)
                    refresh = time.monotonic() + 100
                except Exception:
                    refresh = time.monotonic() + 30
            try:
                clients = await read_gateway(session, "lanstatistics", gateway.associations)
                update_clients(directory, clients)
                network = "AT&T gateway · " + time.strftime("%H:%M:%S")
                if not directory:
                    network += " · Names unavailable"
            except Exception as error:
                router_watch.missing.clear()
                network = "Gateway unavailable · Last snapshot held · " + type(error).__name__
            await asyncio.sleep(12)


radio_log=airwaves.RadioLog(db,cfg["salt"],library)


async def nearby_radios():
    global nearby
    request_at=0
    while True:
        tick=time.monotonic()
        try:
            trigger=tick>=request_at
            if trigger: request_at=tick+20
            rows,code=await asyncio.to_thread(airwaves.sample,trigger)
            radio_log.last=time.time()
            if trigger:
                radio_log.status="Windows scan accepted" if code==0 else f"Cached only · Windows {code}"
            for mac,label,mhz,rssi,when,frame in rows:
                address=mac.hex(":").lower().encode()
                ref=hmac.new(cfg["salt"].encode(),address,hashlib.sha256).hexdigest()[:8]
                radio_log.record(radio_log.pc,"PC Wi-Fi",ref,label,mhz,rssi,when,localAddress=bool(mac[0]&2))
                if frame and radio_log.last-when<=20:
                    read_location(bytes([13])+frame,"PC Wi-Fi",mhz,when)
            nearby=len(radio_log.pc)
        except Exception as error:
            radio_log.status="Windows Wi-Fi unavailable · "+str(error)[:80]
            nearby=None
        await asyncio.sleep(max(.1,2-(time.monotonic()-tick)))

key=secrets.token_hex()
receiver_file=root/"pixel.key"
if not receiver_file.exists():
    receiver_file.write_text(secrets.token_hex(24),encoding="ascii")
pixel=Receiver(receiver_file.read_text(encoding="ascii").strip())
pixel.radios=radio_log
pixel.library=library
db.executescript("""
CREATE TEMP TRIGGER archive_presence AFTER INSERT ON events
BEGIN
    INSERT INTO measurements(device,stamp,session,reading)
    VALUES(NEW.id,NEW.t,archive_run(),json_object('source','Presence','event',NEW.event,'signal',NEW.rssi));
END;
CREATE TEMP TRIGGER archive_signal AFTER INSERT ON radio_observations
WHEN NEW.source NOT IN ('PC BLE','PC Wi-Fi','Pixel Wi-Fi')
BEGIN
    INSERT INTO measurements(device,stamp,session,reading)
    VALUES(NEW.ref,NEW.stamp,archive_run(),json_object('source',NEW.source,'mhz',NEW.mhz,'signal',NEW.dbm));
END;
""")
status="Starting"
delivery="No pushes this session"
def log(k,event):
    db.execute("insert into events values(?,?,?,?)",(int(time.time()),k,event,round(devices[k]["r"])))
remote_id = {"last": None, "strength": None, "format": ""}


def remote_id_format(payload):
    # OpenDroneID service data begins with application code and message counter.
    if len(payload) < 27 or payload[0] != 0x0D:
        return ""
    header = payload[2]
    if header & 15 > 2:
        return ""
    if len(payload) == 27 and header >> 4 <= 5:
        return "Single message"
    if header >> 4 == 15 and payload[3] == 25 and 1 <= payload[4] <= 9:
        if len(payload) == 5 + 25*payload[4] and all(
                b >> 4 <= 5 and (b & 15) == (header & 15) for b in payload[5::25]):
            return "Message pack"
    return ""


def read_location(payload,source,frequency=None,stamp=None):
    if not remote_id_format(payload):return
    if stamp and radio_log.air and radio_log.air["stamp"]>=stamp:return
    for i in range(5 if payload[2]>>4==15 else 2,len(payload),25):
        if payload[i]>>4==1:
            flags,heading,speed,_,lat,lon=struct.unpack_from('<BBBbii',payload,i+1)
            radio_log.aircraft(lat,lon,flags,heading,speed,source,frequency)
            if stamp and radio_log.air and radio_log.air["source"]==source:radio_log.air["stamp"]=stamp
            break


def seen(device,a):
    if not -127<a.rssi<0: return
    packet = a.service_data.get("0000fffa-0000-1000-8000-00805f9b34fb",b"")
    signal_format = remote_id_format(packet)
    if signal_format:
        read_location(packet,"PC Bluetooth")
        remote_id.update(last=time.time(),strength=a.rssi,format=signal_format)
    k=hashlib.sha256((cfg["salt"]+device.address).encode()).hexdigest()[:10]
    if k == pixel.target:
        pixel.reading("pc", a.rssi)
    t=time.monotonic()
    if k in devices and t-devices[k]["last"]>45:
        log(k, "Signal lost")
        checkpoint(k,tracks.pop(k),devices.pop(k))
    if k not in devices:
        if time.time()-startup<20:
            baseline.add(k)
        devices[k]=dict(r=a.rssi,name="",last=t,near=False,n=0)
        log(k,"Detected")
    d=devices[k]
    d["mac"]=device.address
    identity.advertisement(d,a)
    d.update(last=t,name=a.local_name or device.name or d["name"])
    if t-d.get("loggedAt",0)>=2:
        d["loggedAt"]=t
        library.record(k,source="PC BLE",signal=a.rssi,name=d["name"])
        db.execute("insert or ignore into radio_observations values(?,?,?,?,?)",("PC BLE",k,int(time.time()),None,a.rssi))
    track = observe(k, d, a.rssi)
    d["r"] = track.filtered
    if d["near"] and not track.strong:
        d["near"]=False
        log(k,"Below range")


async def push(msg):
    global delivery
    try:
        async with ClientSession() as c:
            async with c.post("https://ntfy.sh/"+cfg["topic"],data=msg,timeout=10,allow_redirects=False) as r:
                delivery="Accepted by ntfy" if r.status==200 else "Failed HTTP "+str(r.status)
    except Exception as e: delivery="Failed "+type(e).__name__
async def scan():
    global status
    while True:
        try:
            async with BleakScanner(seen):
                status="Scanning"
                await asyncio.Future()
        except Exception as e:
            status="Retrying "+str(e)
            await asyncio.sleep(10)
async def monitor():
    clean=ready=flush=0
    while True:
        t=time.monotonic()
        if t>=clean:
            db.execute("delete from radio_observations where stamp<?",(time.time()-86400,))
            db.execute("delete from events where t<?",(time.time()-604800,))
            db.execute("delete from visits where last<?",(time.time()-604800,))
            clean=t+3600
        if t>=flush:
            for k,d in devices.items():
                checkpoint(k,tracks[k],d)
            flush=t+15
        for k,d in list(devices.items()):
            if t-d["last"]>45:
                log(k,"Signal lost")
                checkpoint(k,tracks.pop(k),d)
                baseline.discard(k)
                del devices[k]
            elif not d["near"] and tracks[k].strong and t-d["last"]<12:
                d["near"]=True
                log(k,"In range")
                if cfg["on"] and t>=ready and k not in baseline:
                    ready=t+120
                    asyncio.create_task(push("BeaconDesk: "+("New" if tracks[k].visits==1 else "Returning")+" Bluetooth signal in range. Ref "+k[-4:]+""))
        if pixel.target:
            pixel.snapshot()
        await asyncio.sleep(1)
async def page(req):
    if req.host!="127.0.0.1:18769": raise web.HTTPForbidden()
    if req.path in ("/dashboard.css","/dashboard.js","/signals.js","/signals.css","/routes.js"):
        return web.FileResponse(Path(__file__).with_name(req.path[1:]),headers={"Cache-Control":"no-store"})
    return web.Response(text=Path(__file__).with_name("index.html").read_text(encoding="utf8").replace("__KEY__",key),content_type="text/html",headers={"Cache-Control":"no-store"})
async def api(req):
    if req.headers.get("X-Key")!=key: raise web.HTTPForbidden()
    p=await req.json()
    if "setHome" in p:
        try: cfg["home"]=radar.home_value(p["setHome"])
        except ValueError as error: raise web.HTTPBadRequest(text=str(error))
        save()
        return web.json_response(dict(home=cfg["home"]),headers={"Cache-Control":"no-store"})
    if p.get("radar"):
        live=radar.live_entries(time.time(),time.monotonic(),devices,wifi,tracks,radio_log,remote_id)
        return web.json_response(sky.reply(cfg.get("home"),live,radio_log.air,cfg["known"],cfg["aliases"]),headers={"Cache-Control":"no-store"})
    archived=library.query(p)
    if archived is not None:
        return web.json_response(archived,headers={"Cache-Control":"no-store"})
    if "tile" in p:
        return await library.imagery(p["tile"],p.get("savedOnly",False))
    if p.get("radioHistory"):
        return web.json_response(radio_log.history())
    if "restoreTrial" in p:
        pixel.restore(p["restoreTrial"])
    if "receiver" in p:
        target=p["receiver"]
        if target and target not in devices:
            raise web.HTTPBadRequest(text="Signal has expired. Choose a live signal.")
        pixel.select(target,devices[target]["mac"] if target else "")
    if "fixPixel" in p:
        pixel.set_fixed(bool(p["fixPixel"]))
    if "measure" in p:
        pixel.start(p["measure"])
    if "limit" in p:
        cfg["limit"]=max(-95,min(-35,int(p["limit"])))
        for k,d in devices.items():
            d["near"]=False
            tracks[k].strong=False
            tracks[k].candidate=None
    handle_device(p)
    if "forget" in p:
        cfg["known"].pop(p["forget"],None)
        if p["forget"] in cfg["verified"]:
            cfg["verified"].remove(p["forget"])
    if "on" in p: cfg["on"]=bool(p["on"])
    if "lanAlerts" in p:
        cfg["lanAlerts"]=bool(p["lanAlerts"])
    if "lookup" in p:
        query=str(p["lookup"])[:120].strip()
        return web.json_response(dict(vendor=identity.vendor(query),kind=identity.identify(query)[0]))
    if p and not ("restoreTrial" in p or "receiver" in p or "measure" in p or "fixPixel" in p): save()
    if p.get("test"): await push("BeaconDesk test notification")
    def inventory(source):
        return {k:details(k,d) for k,d in source.items()}
    return web.json_response(dict(radios=radio_log.snapshot(),remoteId=remote_id,pixel=pixel.snapshot(),visits=db.execute("select * from visits order by last desc limit 120").fetchall(),wall=time.time(),nearby=nearby,wifi=inventory(wifi),network=network,status=status,delivery=delivery,now=time.monotonic(),devices=inventory(devices),history=db.execute("select * from events order by rowid desc limit 100").fetchall(),**{k:v for k,v in cfg.items() if k!="salt"}))
async def background(app):
    phone_app=web.Application(client_max_size=24576)
    phone_app.router.add_post("/pixel",pixel.phone)
    phone_app.router.add_get("/hello",pixel.hello)
    phone_runner=web.AppRunner(phone_app,access_log=None)
    await phone_runner.setup()
    await web.TCPSite(phone_runner,"127.0.0.1",18770).start()
    tasks=[asyncio.create_task(f()) for f in (scan,monitor,neighbors,nearby_radios)]
    tasks.append(asyncio.create_task(asyncio.to_thread(identity.load_registry, root)))
    if "--headless" not in __import__("sys").argv:
        asyncio.get_running_loop().call_later(1,webbrowser.open,"http://127.0.0.1:18769/")
    tasks.append(asyncio.create_task(library.snapshots()))
    yield
    await phone_runner.cleanup()
    for task in tasks: task.cancel()
    await asyncio.gather(*tasks,return_exceptions=True)
    for k,track in tracks.items():
        checkpoint(k,track,devices.get(k) or wifi.get(k,{}))
    db.close()
if __name__=="__main__":
    app=web.Application()
    app.add_routes([web.get("/",page),web.get("/dashboard.css",page),web.get("/dashboard.js",page),web.get("/signals.css",page),web.get("/signals.js",page),web.get("/routes.js",page),web.post("/api",api)])
    app.cleanup_ctx.append(background)
    web.run_app(app,host="127.0.0.1",port=18769)


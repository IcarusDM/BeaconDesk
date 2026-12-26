"""Receive decoded Windows Wi-Fi access point observations via Native Wi-Fi."""
import ctypes as c
import hashlib
import statistics
import math
import json
import hmac
import sqlite3
import time
from collections import deque

class Interface(c.Structure):
    _fields_=[("guid",c.c_ubyte*16),("name",c.c_wchar*256),("state",c.c_uint32)]

class SSID(c.Structure):
    _fields_=[("size",c.c_uint32),("value",c.c_ubyte*32)]

class BSS(c.Structure):
    _fields_=[
        ("ssid",SSID),("phyId",c.c_uint32),("bssid",c.c_ubyte*6),
        ("type",c.c_uint32),("phy",c.c_uint32),("level",c.c_int32),
        ("quality",c.c_uint32),("reg",c.c_uint8),("period",c.c_uint16),
        ("ts",c.c_uint64),("received",c.c_uint64),("cap",c.c_uint16),
        ("frequency",c.c_uint32),("rates",c.c_uint32),("rateSet",c.c_uint16*126),
        ("offset",c.c_uint32),("length",c.c_uint32)]

def sample(request=False):
    dll=c.WinDLL("wlanapi.dll")
    ptr=c.c_void_p
    code=c.c_uint32
    out=c.POINTER(ptr)
    dll.WlanOpenHandle.argtypes=[code,ptr,c.POINTER(code),out]
    dll.WlanEnumInterfaces.argtypes=[ptr,ptr,out]
    dll.WlanScan.argtypes=[ptr,ptr,ptr,ptr,ptr]
    dll.WlanGetNetworkBssList.argtypes=[ptr,ptr,ptr,code,code,ptr,out]
    dll.WlanFreeMemory.argtypes=[ptr]
    dll.WlanCloseHandle.argtypes=[ptr,ptr]
    def check(v):
        if v: raise OSError(v, "Windows Wi-Fi")
    handle,listing,version=ptr(),ptr(),code()
    check(dll.WlanOpenHandle(2,None,c.byref(version),c.byref(handle)))
    observations=[]
    scan=None
    try:
        check(dll.WlanEnumInterfaces(handle,None,c.byref(listing)))
        size=code.from_address(listing.value).value
        if not size:raise RuntimeError("No Wi-Fi adapter")
        for i in range(min(size,16)):
            adapter=Interface.from_address(listing.value+8+c.sizeof(Interface)*i)
            if adapter.state==0:continue
            if request:scan=dll.WlanScan(handle,c.byref(adapter),None,None,None)
            items=ptr()
            check(dll.WlanGetNetworkBssList(handle,c.byref(adapter),None,3,False,None,c.byref(items)))
            try:
                length,count=(code*2).from_address(items.value)
                if length<8+count*c.sizeof(BSS) or count>8192:
                    raise RuntimeError("Invalid Wi-Fi results")
                for n in range(count):
                    bss=BSS.from_address(items.value+8+n*c.sizeof(BSS))
                    if bss.ssid.size>32 or not -126<=bss.level<=-1:continue
                    freq=bss.frequency//1000
                    when=bss.received/10000000-11644473600
                    if not time.time()-300<when<=time.time()+1:continue
                    rid=b""
                    base=c.addressof(bss)
                    if c.sizeof(BSS)<=bss.offset and 0<bss.length<=4096 and base+bss.offset+bss.length<=items.value+length:
                        fields=c.string_at(base+bss.offset,bss.length)
                        pos=0
                        while pos+2<=len(fields):
                            tag,nbytes=fields[pos:pos+2]
                            pos+=2
                            if pos+nbytes>len(fields):break
                            if tag==221 and fields[pos:pos+4]==bytes.fromhex("fa0bbc0d"):
                                rid=fields[pos+4:pos+nbytes]
                                break
                            pos+=nbytes
                    observations.append((bytes(bss.bssid),bytes(bss.ssid.value[:bss.ssid.size]).decode("utf8","replace"),freq,bss.level,when,rid))
            finally:
                dll.WlanFreeMemory(items)
    finally:
        if listing.value:dll.WlanFreeMemory(listing)
        dll.WlanCloseHandle(handle,None)
    return observations,scan

def local_address(first_octet):
    """True for a randomized or locally assigned address, None if unreadable."""
    try:
        return bool(int(first_octet,16)&2)
    except ValueError:
        return None

def channel(f):
    if f==2484:return 14
    if f==5935:return 2
    for lower, upper, origin in ((2412,2472,2407),(5000,5925,5000),(5955,7115,5950)):
        if lower<=f<=upper and (f-origin)%5==0:
            return (f-origin)//5
    return None


class RadioLog:
    def __init__(self,db,salt,library):
        self.library=library
        self.db=db
        self.salt=salt.encode()
        self.pc={}
        self.phone={}
        self.cells=[]
        self.status="Starting"
        self.last=0
        self.next=0
        self.mobile=0
        self.lastWifi=0
        self.lastCells=0
        self.air=None
        self.lastFrame=None
        self.cellStatus="Waiting for Pixel"
        self.lastCleanup=0
        self.motion="Unknown"
        self.motionAt=0
        self.db.execute("CREATE TABLE IF NOT EXISTS radio_observations (source TEXT, ref TEXT, stamp INTEGER, mhz INTEGER, dbm INTEGER, PRIMARY KEY (source,ref,stamp))")

    def record(self,store,source,ref,name,mhz,dbm,stamp,sample_id=None,**metadata):
        if not (2000<=mhz<=7200 and -126<=dbm<0 and 0<=time.time()-stamp<300):return
        # Keep sub-second samples even when the rolling radio chart buckets by second.
        if sample_id is None and source=="PC Wi-Fi":
            sample_id="wifi/"+source+"/"+float(stamp).hex()
        if source=="Pixel Wi-Fi" and not sample_id:
            sample_id=f"wifi/legacy/{stamp}"
        if sample_id:
            self.library.record(ref,observed=metadata.get("phoneTimeMs",stamp*1000)/1000,sample_id=sample_id,source=source,
                                signal=dbm,mhz=mhz,name=name,**metadata)
        prev=store.get(ref)
        if prev and prev['stamp']>=stamp:return
        samples=prev['series'] if prev and prev['mhz']==mhz else []
        samples=(samples+[(stamp,dbm)])[-16:]
        store[ref]=dict(ref=ref,label=name[:48],mhz=mhz,channel=channel(mhz),dbm=dbm,stamp=stamp,series=samples)
        self.db.execute("insert or ignore into radio_observations values(?,?,?,?,?)",
                        (source,ref,int(stamp),mhz,dbm))

    def ingest(self,report):
        if not isinstance(report,dict):return
        now=time.time()
        self.mobile=now
        if "cells" in report:
            self.cellStatus=str(report.get("status","No cellular readings"))[:70]
        if report.get('motion') in ('Moving','Still','Unknown'):
            self.motion=report['motion']
            self.motionAt=now
        for entry in report.get("aps",[])[:100]:
            if not isinstance(entry,list) or len(entry) not in (4,7):continue
            addr,f,r,age=entry[:4]
            if not isinstance(addr,str) or not 5<=len(addr)<=24:continue
            if not all(type(v) is int for v in (f,r,age)) or not 0<=age<300:continue
            ref=hmac.new(self.salt,addr.lower().encode(),hashlib.sha256).hexdigest()[:8]
            if len(entry)==7:
                tick,wall,boot=entry[4:]
                if not all(type(n) is int for n in (tick,wall,boot)) or not 0<wall<2**53:continue
                self.record(self.phone,"Pixel Wi-Fi",ref,"",f,r,now-age,
                            f"wifi/pixel/{boot}/{tick}",elapsedMicros=tick,phoneTimeMs=wall,
                            localAddress=local_address(addr[:2]))
            else:
                # Older receivers report only whole seconds of age.
                self.record(self.phone,"Pixel Wi-Fi",ref,"",f,r,int(now)-age)
        frame=report.get("aircraft")
        if isinstance(frame,list) and len(frame)==7 and all(type(v) is int for v in frame) and frame!=self.lastFrame:
            self.lastFrame=frame
            self.aircraft(*frame[:5],source="Pixel · Wi-Fi beacon" if frame[5] else "Pixel · Aware",frequency=frame[5])
        if "cells" not in report:return
        cells=[]
        for row in report.get("cells",[])[:50]:
            if not isinstance(row,list) or len(row)!=6:continue
            mode,band,ch,dbm,age,serving=row
            if mode not in ("LTE","NR","GSM","WCDMA","Other"):continue
            if not all(type(v) is int for v in (band,ch,dbm,age)) or not (-160<=dbm<0 and 0<=age<=300):continue
            cells.append(dict(mode=mode,band=band,channel=ch,dbm=dbm,stamp=int(now)-age,serving=bool(serving)))
        self.cells=cells
        signature=sorted((c["mode"],c["band"],c["channel"],c["stamp"]) for c in cells)
        if cells and signature!=self.lastCells:
            for i,c in enumerate(cells):
                self.db.execute("insert or ignore into radio_observations values(?,?,?,?,?)",
                    ("Cell",f"{c['mode']} band {c['band']} channel {c['channel']} #{i}",c['stamp'],None,c['dbm']))
            self.lastCells=signature

    def aircraft(self,lat,lon,flags,angle,speed,source,frequency=None):
        if not (-900000000<=lat<=900000000 and -1800000000<=lon<=1800000000) or (lat,lon)==(0,0):return
        if not all(0<=v<=255 for v in (flags,angle,speed)):return
        bearing=angle+(180 if flags&2 else 0)
        velocity=speed*.75+63.75 if flags&1 else speed*.25
        self.air=dict(lat=lat/1e7,lon=lon/1e7,heading=bearing if angle<180 else None,
                      speed=round(velocity*2.23694,1) if velocity<255 else None,
                      source=source,mhz=frequency,stamp=time.time())

    def history(self):
        return self.db.execute("select source,ref,stamp,mhz,dbm from radio_observations where stamp>=? order by stamp desc limit 5000",(time.time()-86400,)).fetchall()

    def snapshot(self):
        now=time.time()
        if now-self.lastCleanup>20:
            self.logCount=self.db.execute("select count(*) from radio_observations where stamp>=?",(now-86400,)).fetchone()[0]
            self.lastCleanup=now
        def current(store):
            for k in list(store):
                if now-store[k]['stamp']>180: del store[k]
            return sorted(store.values(),key=lambda row:-row['dbm'])
        return dict(total=self.logCount,air=self.air if self.air and now-self.air["stamp"]<45 else None,pc=current(self.pc),phone=current(self.phone),status=self.status,
                    last=self.last,phoneAt=self.mobile,motion=self.motion if now-self.motionAt<6 else 'Unknown',
                    cells=[c for c in self.cells if now-c['stamp']<180],cellStatus=self.cellStatus)


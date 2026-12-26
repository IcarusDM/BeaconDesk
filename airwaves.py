"""Receive decoded Windows Wi-Fi access point observations via Native Wi-Fi."""
import ctypes as c
import time
import wifi_info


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
                    fields=rid=b""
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
                    observations.append((bytes(bss.bssid),bytes(c.string_at(c.addressof(bss.ssid)+4,bss.ssid.size)).decode("utf8","replace"),freq,bss.level,when,rid,wifi_info.windows(fields,bss.cap,bss.phy,bss.quality)))
            finally:
                dll.WlanFreeMemory(items)
    finally:
        if listing.value:dll.WlanFreeMemory(listing)
        dll.WlanCloseHandle(handle,None)
    return observations,scan

def channel(f):
    if f==2484:return 14
    if f==5935:return 2
    for lower, upper, origin in ((2412,2472,2407),(5000,5925,5000),(5955,7115,5950)):
        if lower<=f<=upper and (f-origin)%5==0:
            return (f-origin)//5
    return None

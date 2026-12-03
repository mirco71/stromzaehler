#!/usr/bin/env python3
import configparser, glob, logging, time, signal, threading, os
import serial
import paho.mqtt.client as mqtt
START=b'\x1b'*4+b'\x01'*4
ESC=b'\x1b'*4
END=ESC+b'\x1a'
MAP={1: 'bezug',2:'einspeisung'}
OBIS={(1,8,0):('bezug',30),(2,8,0):('einspeisung',30),(16,7,0):('leistung',27),(1,7,0):('leistung_bezug',27),(2,7,0):('leistung_einspeisung',27),(36,7,0):('leistung_l1',27),(56,7,0):('leistung_l2',27),(76,7,0):('leistung_l3',27),(1,8,1):('bezug_tarif1',30),(1,8,2):('bezug_tarif2',30)}
def crc(data):
    c=0xffff
    for b in data:
        c ^= b
        for _ in range(8): c=(c>>1)^ (0x8408 if c&1 else 0)
    return c^0xffff

def frames(buf):
    while True:
        i=buf.find(START)
        if i<0:
            del buf[:-7]; return
        del buf[:i]
        p=8; payload=bytearray()
        while True:
            if p>=len(buf): return
            if buf[p]!=27:
                payload.append(buf[p]); p+=1; continue
            if len(buf)<p+4: return
            if buf[p:p+4]!=ESC:
                payload.append(buf[p]); p+=1; continue
            if len(buf)<p+5: return
            if buf[p:p+5]==END:
                if len(buf)<p+8: return
                raw=bytes(buf[:p+8]); fill=buf[p+5]; del buf[:p+8]
                if fill<=3 and fill<=len(payload) and (not fill or payload[-fill:]==b'\0'*fill) and crc(raw[:-2])==int.from_bytes(raw[-2:],'little'):
                    yield bytes(payload[:-fill] if fill else payload)
                else: logging.warning('SML CRC/Fuellbytes ungueltig')
                break
            if buf[p:p+5]==ESC+b'\x1b':
                if len(buf)<p+8: return
                if buf[p:p+8]==ESC*2:
                    payload.extend(ESC); p+=8; continue
            del buf[:p+1]; break

def tl(data,p,depth=0):
    if depth>32: raise ValueError('depth')
    b=data[p]; p+=1; typ=b&0x70; n=b&15; count=1
    while b&128:
        b=data[p]; p+=1; count+=1
        if count>8 or b&0x70: raise ValueError('TL')
        n=(n<<4)|(b&15)
    if typ==0x70:
        if n>len(data): raise ValueError('list')
        out=[]
        for _ in range(n):
            v,p=tl(data,p,depth+1); out.append(v)
        return out,p
    n-=count
    if n<0 or p+n>len(data): raise ValueError('length')
    v=data[p:p+n]; p+=n
    if typ==0: return (v if n else None),p
    if typ in (0x50,0x60): return int.from_bytes(v,'big',signed=typ==0x50),p
    if typ==0x40: return bool(int.from_bytes(v,'big')),p
    raise ValueError('type')

def readings(data):
    # SML list entries: list of 7, six-byte OBIS object name.
    out={}
    for i in range(len(data)-8):
        if data[i:i+4]!=b'\x77\x07\x01\x00': continue
        key=tuple(data[i+4:i+7]); spec=OBIS.get(key)
        if not spec: continue
        try:
            e,_=tl(data,i); unit,scale,value=e[3:6]
            if unit!=spec[1] or type(value)!=int or (scale is not None and (type(scale)!=int or not -12<=scale<=12)): continue
            v=value*10**(scale or 0)
            if unit==30: v/=1000
            out[spec[0]]=format(v,'.12g')
        except (ValueError,IndexError,TypeError): continue
    return out

def device(path):
    if path!='auto': return path
    for pattern in ('/dev/serial/by-id/*','/dev/ttyUSB*','/dev/ttyACM*'):
        found=sorted(glob.glob(pattern))
        if len(found)==1: return found[0]
        if len(found)>1: raise OSError('Mehrere USB-Geraete: serial.port in config.ini setzen')
    raise OSError('Kein USB-Lesekopf gefunden')

def main():
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s')
    c=configparser.ConfigParser(interpolation=None); c.read(os.path.join(os.path.dirname(os.path.abspath(__file__)),'config.ini'))
    m=c['mqtt']; s=c['serial']; interval=c.getfloat('general','interval'); prefix=m['prefix'].strip('/')
    if interval<=0 or not prefix: raise ValueError('Konfiguration ungueltig')
    stop=threading.Event(); connected=threading.Event()
    for sig in (signal.SIGTERM,signal.SIGINT): signal.signal(sig,lambda *_:stop.set())
    client=mqtt.Client(client_id=m['client_id'],protocol=mqtt.MQTTv311)
    if m.get('username'): client.username_pw_set(m['username'],m.get('password',''))
    client.will_set(prefix+'/status','offline',qos=1,retain=True)
    def on_connect(cl,ud,flags,rc,*args):
        if rc==0: connected.set(); logging.info('MQTT verbunden')
        else: logging.error('MQTT Fehler %s',rc)
    def on_disconnect(*args): connected.clear()
    client.on_connect=on_connect; client.on_disconnect=on_disconnect
    client.reconnect_delay_set(1,30); client.max_queued_messages_set(30)
    client.connect_async(m['host'],m.getint('port'),60); client.loop_start()
    last=0; last_data=0; online=False; pending={}
    def status(value):
        if connected.is_set(): client.publish(prefix+'/status',value,qos=1,retain=True)
    try:
        while not stop.is_set():
            try:
                port=device(s['port']); logging.info('Oeffne %s',port)
                with serial.Serial(port,s.getint('baudrate'),timeout=0.25) as ser:
                    buf=bytearray(); last_data=0; pending.clear(); online=False; status('offline')
                    while not stop.is_set():
                        buf.extend(ser.read(min(4096,ser.in_waiting or 1)))
                        if len(buf)>65536: buf.clear()
                        for frame in frames(buf):
                            vals=readings(frame)
                            if vals: pending.update(vals); last_data=time.monotonic()
                        now=time.monotonic()
                        if not connected.is_set(): online=False
                        elif last_data and now-last_data<10:
                            if not online: status('online'); online=True
                            if pending and now-last>=interval:
                                for k,v in pending.items(): client.publish(prefix+'/'+k,v,qos=1,retain=True)
                                client.publish(prefix+'/timestamp',str(int(time.time())),qos=1,retain=True)
                                pending.clear(); last=now
                        elif online or now-last>=interval:
                            status('offline'); online=False; pending.clear(); last=now
            except (OSError,serial.SerialException) as e:
                logging.warning('%s',e); status('offline'); stop.wait(3)
    finally:
        if connected.is_set():
            try: client.publish(prefix+'/status','offline',qos=1,retain=True).wait_for_publish(timeout=2)
            except Exception: pass
        client.disconnect(); client.loop_stop()
if __name__=='__main__': main()

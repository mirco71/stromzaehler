#!/usr/bin/env python3
import configparser, glob, logging, time, signal, threading, os
import serial
import paho.mqtt.client as mqtt
START=b'\x1b'*4+b'\x01'*4
ESC=b'\x1b'*4
END=ESC+b'\x1a'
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
        if len(found)>1: raise OSError('Mehrere USB-Geraete: serial_port in config.ini setzen')
    raise OSError('Kein USB-Lesekopf gefunden')

class Link:
    """Gemeinsame MQTT-Verbindung fuer alle Zaehler-Threads."""
    def __init__(self,qos,retain):
        self.client=None; self.qos=qos; self.retain=retain
        self.connected=threading.Event(); self.stop=threading.Event()
        self.epoch=0  # steigt bei jedem Verbindungsaufbau; Status wird dann erneut gesendet
    def publish(self,topic,value):
        self.client.publish(topic,value,qos=self.qos,retain=self.retain)

def run_meter(name,port,baud,prefix,interval,link):
    sent=[None]  # (epoch, Wert) des zuletzt gesendeten Status
    def status(value):
        if link.connected.is_set() and sent[0]!=(link.epoch,value):
            link.publish(prefix+'/status',value); sent[0]=(link.epoch,value)
    def not_sent(value): return sent[0]!=(link.epoch,value)
    last=0; last_data=0; online=False; pending={}
    while not link.stop.is_set():
        try:
            dev=device(port); logging.info('%s: oeffne %s',name,dev)
            with serial.Serial(dev,baud,timeout=0.25) as ser:
                buf=bytearray(); last_data=0; pending.clear(); online=False; last=0
                status('offline')
                while not link.stop.is_set():
                    buf.extend(ser.read(min(4096,ser.in_waiting or 1)))
                    if len(buf)>65536: buf.clear()
                    for frame in frames(buf):
                        last_data=time.monotonic()  # gueltiger SML-Frame = Zaehler lebt
                        vals=readings(frame)
                        if vals: pending.update(vals)
                    now=time.monotonic()
                    if not link.connected.is_set(): online=False
                    elif last_data and now-last_data<10:
                        if not online: status('online'); online=True
                        if pending and now-last>=interval:
                            for k,v in pending.items(): link.publish(prefix+'/'+k,v)
                            link.publish(prefix+'/timestamp',str(int(time.time())))
                            pending.clear(); last=now
                    elif online or not_sent('offline'):
                        status('offline'); online=False; pending.clear(); last=now
        except (OSError,serial.SerialException) as e:
            logging.warning('%s: %s',name,e); status('offline'); link.stop.wait(3)
        except Exception:
            logging.exception('%s: unerwarteter Fehler',name); status('offline'); link.stop.wait(3)
    try: status('offline')
    except Exception: pass

def main():
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(threadName)s %(message)s')
    c=configparser.ConfigParser(interpolation=None)
    if not c.read(os.path.join(os.path.dirname(os.path.abspath(__file__)),'config.ini')):
        raise ValueError('config.ini nicht gefunden')
    logging.getLogger().setLevel(getattr(logging,c.get('general','log_level',fallback='INFO').upper(),logging.INFO))
    m=c['mqtt']; interval=c.getfloat('general','interval'); base=m.get('base_topic','stromzaehler').strip('/')
    qos=m.getint('qos',fallback=0); retain=m.getboolean('retain',fallback=True)
    if interval<=0 or not base or qos not in (0,1,2): raise ValueError('Konfiguration ungueltig')
    meters=[]
    for sec in c.sections():
        if not sec.startswith('zaehler') or not c.getboolean(sec,'enabled',fallback=True): continue
        s=c[sec]; proto=s.get('protocol','sml').strip().lower()
        if proto!='sml': raise ValueError('%s: Protokoll %s nicht unterstuetzt'%(sec,proto))
        meters.append((s.get('name',sec), s['serial_port'].strip(), s.getint('baudrate',fallback=9600),
                       s.get('topic',base+'/'+sec).strip('/')))
    if not meters: raise ValueError('Kein aktiver Zaehler in config.ini')
    ports=[x[1] for x in meters if x[1]!='auto']
    topics=[x[3] for x in meters]
    if len(set(ports))!=len(ports): raise ValueError('Ein serielles Geraet ist mehreren Zaehlern zugewiesen')
    if len(set(topics))!=len(topics): raise ValueError('Ein Topic ist mehreren Zaehlern zugewiesen')

    link=Link(qos,retain)
    for sig in (signal.SIGTERM,signal.SIGINT): signal.signal(sig,lambda *_:link.stop.set())
    try:  # paho-mqtt 2.x
        client=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,client_id=m['client_id'],protocol=mqtt.MQTTv311)
    except AttributeError:  # paho-mqtt 1.x
        client=mqtt.Client(client_id=m['client_id'],protocol=mqtt.MQTTv311)
    link.client=client
    if m.get('username'): client.username_pw_set(m['username'],m.get('password',''))
    # Ein LWT pro Verbindung: setzt nur den Gesamtstatus; die Zaehler-Status sind
    # bei Absturz nicht betroffen und bleiben mit timestamp pruefbar.
    client.will_set(base+'/status','offline',qos=1,retain=True)
    def on_connect(cl,ud,flags,rc,*args):
        if rc==0:
            link.epoch+=1; link.connected.set(); logging.info('MQTT verbunden')
            cl.publish(base+'/status','online',qos=1,retain=True)
        else: logging.error('MQTT Fehler %s',rc)
    def on_disconnect(*args): link.connected.clear()
    client.on_connect=on_connect; client.on_disconnect=on_disconnect
    client.reconnect_delay_set(1,30); client.max_queued_messages_set(30)
    client.connect_async(m['host'],m.getint('port'),60); client.loop_start()

    threads=[threading.Thread(target=run_meter,args=(n,p,b,t,interval,link),name=n,daemon=True) for n,p,b,t in meters]
    for th in threads: th.start()
    while not link.stop.is_set(): link.stop.wait(1)
    for th in threads: th.join(5)
    try:
        if link.connected.is_set(): client.publish(base+'/status','offline',qos=1,retain=True).wait_for_publish(timeout=2)
    except Exception: pass
    client.disconnect(); client.loop_stop()
if __name__=='__main__': main()

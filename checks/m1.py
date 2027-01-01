import time
from studio.device import Link,encode
from gate import pictures
from PIL import Image
from io import BytesIO
assert Image.open(BytesIO(encode([Image.new("RGB",(128,128),c) for c in ("red","blue")]))).n_frames==2
device=Link()
data=pictures()
frames=[data["/"+str(i)+".gif"] for i in range(5)]
frames[1]=data["/motion.gif"]
device.start()
try:
    time.sleep(1)
    device.desired=frames,98,{"Brightness":80}
    for _ in range(25):
        if device.downloads>=5 or device.status not in ("Connecting","Connected"):break
        time.sleep(1)
    time.sleep(3)
    from panels import screens,lighting
    print(device.status,device.sent,device.downloads,screens(device.host,device.token),lighting(device.host,device.token)["Brightness"])
    assert device.sent==device.downloads==5
finally:
    device.stop()
    print(device.status)
    assert device.status=="Restored"


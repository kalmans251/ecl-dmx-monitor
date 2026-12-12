"""Anonymous short-lived bounding-box tracks; session visit count, not identities."""
import math

def overlap(a,b):
    x=max(0,min(a[2],b[2])-max(a[0],b[0]))
    y=max(0,min(a[3],b[3])-max(a[1],b[1]))
    inter=x*y
    area=lambda q:max(1,(q[2]-q[0])*(q[3]-q[1]))
    return inter/max(1,area(a)+area(b)-inter)

def distance(a,b):
    return math.hypot((a[0]+a[2]-b[0]-b[2])*.5,(a[1]+a[3]-b[1]-b[3])*.5)

class VisitorCounter:
    def __init__(self,max_missing=2.0):
        self.total=0;self.next_id=1;self.tracks={};self.max_missing=max_missing
    def update(self,boxes,now):
        self.tracks={k:t for k,t in self.tracks.items() if now-t["last"]<=self.max_missing}
        # Match each detection to at most one existing track, using IoU and
        # bounded center distance; no face or appearance embeddings.
        pairs=[]
        for i,d in enumerate(boxes):
            b=d["box"]
            for k,t in self.tracks.items():
                a=t["box"];dt=max(0.,now-t["last"])
                scale=max(20.,min(a[3]-a[1],b[3]-b[1]))
                dist=distance(a,b)/scale
                iou=overlap(a,b)
                if iou>=.15 or dist<=min(.80,.32+dt*.45):
                    pairs.append((iou-.40*dist,k,i))
        used=set();matched=set();assigned={}
        for _,k,i in sorted(pairs,reverse=True):
            if k in used or i in matched:continue
            used.add(k);matched.add(i);assigned[i]=k
        for i,d in enumerate(boxes):
            k=assigned.get(i)
            if k is None:
                k=self.next_id;self.next_id+=1
                self.tracks[k]={"box":d["box"],"last":now,"hits":0,"counted":False}
            t=self.tracks[k]
            # Two successive observations within one second confirm a visit.
            if now-t["last"]>1.0 and not t["counted"]:t["hits"]=0
            t["box"]=d["box"];t["last"]=now;t["hits"]+=1
            if t["hits"]>=2 and not t["counted"]:
                self.total+=1;t["counted"]=True
            d["track_id"]=k
        return self.total

"""Local person-only detection, no identity recognition, no image recording.

YOLOX-s model and input/output convention: OpenCV Zoo, Apache-2.0.
https://github.com/opencv/opencv_zoo/tree/main/models/object_detection_yolox
"""
import argparse
import hashlib
import math
from pathlib import Path
import threading
import time
import urllib.request
from visitor_counter import VisitorCounter

ROOT=Path(__file__).resolve().parent
MODEL=ROOT/"models"/"object_detection_yolox_2022nov.onnx"
MODEL_URL="https://huggingface.co/opencv/object_detection_yolox/resolve/main/object_detection_yolox_2022nov.onnx"
MODEL_SHA256="c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063"

def sha256(path):
    h=hashlib.sha256()
    with open(path,"rb") as stream:
        for data in iter(lambda:stream.read(1024*1024),b""):h.update(data)
    return h.hexdigest()

def download_model():
    if MODEL.is_file() and sha256(MODEL)==MODEL_SHA256:
        print("YOLOX model verified:",MODEL);return
    MODEL.parent.mkdir(parents=True,exist_ok=True)
    tmp=MODEL.with_suffix(".onnx.part")
    try:
        with urllib.request.urlopen(MODEL_URL,timeout=60) as src,open(tmp,"wb") as dst:
            size=0
            while True:
                chunk=src.read(1024*1024)
                if not chunk:break
                size+=len(chunk)
                if size>50*1024*1024:raise RuntimeError("Unexpected model size")
                dst.write(chunk)
        if sha256(tmp)!=MODEL_SHA256:raise RuntimeError("Model SHA256 mismatch")
        tmp.replace(MODEL)
        print("YOLOX model verified:",MODEL)
    finally:
        if tmp.exists():tmp.unlink()

def clip_box(x,y,w,h,width,height):
    x1=max(0,min(width,int(round(x))))
    y1=max(0,min(height,int(round(y))))
    x2=max(0,min(width,int(round(x+w))))
    y2=max(0,min(height,int(round(y+h))))
    return [x1,y1,x2,y2] if x2-x1>=3 and y2-y1>=3 else None

class YoloPerson:
    method="YOLOX-s / OpenCV DNN"
    def __init__(self,cv,np,path,confidence,device='auto',gpu_index=0):
        self.cv=cv;self.np=np;self.confidence=confidence
        # Python handles Unicode Windows paths; OpenCV's narrow filename
        # reader may fail even though the file exists and its hash is correct.
        data=Path(path).read_bytes()
        if hashlib.sha256(data).hexdigest()!=MODEL_SHA256:raise RuntimeError("YOLOX 모델 SHA256 불일치")
        self.session=None;self.net=None;self.provider="CPU";self.warning=""
        if device not in ("auto","gpu","cpu"):raise ValueError("person_device auto/gpu/cpu")
        errors=[]
        try:
            import onnxruntime as ort
            available=ort.get_available_providers()
            candidates=[p for p in ("DmlExecutionProvider","CUDAExecutionProvider") if p in available] if device!="cpu" else []
            if device!="gpu":candidates.append("CPUExecutionProvider")
            for provider in candidates:
                try:
                    options=ort.SessionOptions()
                    options.intra_op_num_threads=2;options.inter_op_num_threads=1
                    options.execution_mode=ort.ExecutionMode.ORT_SEQUENTIAL
                    if provider=="DmlExecutionProvider":options.enable_mem_pattern=False
                    providers=[(provider,{"device_id":str(gpu_index)}),"CPUExecutionProvider"] if provider!="CPUExecutionProvider" else [provider]
                    session=ort.InferenceSession(data,sess_options=options,providers=providers)
                    if session.get_providers()[0]!=provider:raise RuntimeError("provider fallback")
                    name=session.get_inputs()[0].name
                    raw=session.run(None,{name:np.zeros((1,3,640,640),dtype=np.float32)})[0]
                    if raw.shape!=(1,8400,85) or not np.isfinite(raw).all():raise RuntimeError("invalid model output")
                    self.session=session;self.input_name=name;self.provider=provider
                    self.method="YOLOX-s / "+("DirectML GPU" if provider.startswith("Dml") else "CUDA GPU" if provider.startswith("CUDA") else "ONNX CPU")
                    break
                except Exception as e:
                    errors.append(provider+": "+str(e)[:160])
                    print("[Person detection]",errors[-1],flush=True)
        except Exception as e:errors.append(str(e)[:160])
        if self.session is None:
            if device=="gpu":raise RuntimeError("GPU YOLOX unavailable: "+"; ".join(errors))
            self.net=cv.dnn.readNetFromONNX(np.frombuffer(data,dtype=np.uint8))
            self.net.setPreferableBackend(cv.dnn.DNN_BACKEND_OPENCV)
            self.net.setPreferableTarget(cv.dnn.DNN_TARGET_CPU)
            self.method="YOLOX-s / OpenCV CPU"
        self.gpu=self.provider in ("DmlExecutionProvider","CUDAExecutionProvider")
        if device!="cpu" and not self.gpu:self.warning="GPU 미사용 · CPU 대체 (DirectML 설치 확인)"
        grids=[];strides=[]
        for stride in (8,16,32):
            v,u=np.mgrid[:640//stride,:640//stride]
            grids.append(np.column_stack((u.ravel(),v.ravel())))
            strides.append(np.full((u.size,1),stride,dtype=np.float32))
        self.grid=np.concatenate(grids).astype(np.float32)
        self.stride=np.concatenate(strides)
    def detect(self,frame):
        cv,np=self.cv,self.np
        h,w=frame.shape[:2];ratio=min(640/w,640/h)
        rw,rh=max(1,int(w*ratio)),max(1,int(h*ratio))
        padded=np.full((640,640,3),114,dtype=np.float32)
        padded[:rh,:rw]=cv.cvtColor(cv.resize(frame,(rw,rh)),cv.COLOR_BGR2RGB)
        blob=np.ascontiguousarray(padded.transpose(2,0,1)[None])
        if self.session is not None:
            out=self.session.run(None,{self.input_name:blob})[0]
        else:
            self.net.setInput(blob)
            out=self.net.forward()
        return self.decode(out,w,h,ratio)
    def decode(self,out,w,h,ratio):
        cv,np=self.cv,self.np
        raw=np.asarray(out)
        if raw.shape!=(1,8400,85) or not np.isfinite(raw).all():
            raise RuntimeError("YOLOX 출력 형식 오류")
        d=raw[0]
        # COCO class index 0 is person. Require person to be top class,
        # then use objectness multiplied by its class score.
        score=d[:,4]*d[:,5]
        valid=(score>=self.confidence)&(np.argmax(d[:,5:],axis=1)==0)
        i=np.flatnonzero(valid)
        if not len(i):return []
        xy=(d[i,:2]+self.grid[i])*self.stride[i]
        wh=np.exp(np.clip(d[i,2:4],-12,12))*self.stride[i]
        xy=(xy-wh*.5)/ratio;wh=wh/ratio
        boxes=[];scores=[]
        for pos,size,k in zip(xy,wh,i):
            box=clip_box(*pos,*size,w,h)
            if box is None:continue
            x1,y1,x2,y2=box
            boxes.append([x1,y1,x2-x1,y2-y1]);scores.append(float(score[k]))
        if not boxes:return []
        keep=np.asarray(cv.dnn.NMSBoxes(boxes,scores,self.confidence,.45)).reshape(-1)
        result=[]
        for k in keep[:100]:
            x,y,bw,bh=boxes[int(k)]
            result.append({"box":[x,y,x+bw,y+bh],"confidence":round(scores[int(k)],3)})
        return result

class HogPerson:
    method="OpenCV HOG / SVM"
    def __init__(self,cv,np):
        self.cv=cv;self.np=np
        self.hog=cv.HOGDescriptor()
        self.hog.setSVMDetector(cv.HOGDescriptor_getDefaultPeopleDetector())
    def detect(self,frame):
        cv=self.cv
        h,w=frame.shape[:2];ratio=min(1.,640/w,480/h)
        image=cv.resize(frame,(max(1,round(w*ratio)),max(1,round(h*ratio)))) if ratio<1 else frame
        if image.shape[0]<128 or image.shape[1]<64:return []
        rects,weights=self.hog.detectMultiScale(image,winStride=(8,8),padding=(8,8),scale=1.08)
        candidates=[];scores=[]
        for (x,y,bw,bh),score in zip(rects,weights):
            if float(score)<.5:continue
            b=clip_box(x/ratio,y/ratio,bw/ratio,bh/ratio,w,h)
            if b:
                x1,y1,x2,y2=b
                candidates.append([x1,y1,x2-x1,y2-y1]);scores.append(float(score))
        if not candidates:return []
        keep=self.np.asarray(cv.dnn.NMSBoxes(candidates,scores,.5,.45)).reshape(-1)
        return [{"box":[x,y,x+bw,y+bh],"confidence":None}
                for k in keep[:100] for x,y,bw,bh in [candidates[int(k)]]]

class PersonDetector:
    def __init__(self,camera,cfg=None):
        cfg=cfg or {};self.camera=camera;self.stop=threading.Event();self.lock=threading.Lock()
        self.backend=str(cfg.get("person_detector","auto")).lower()
        if self.backend not in ("auto","hog","yolox"):raise ValueError("person_detector: auto/hog/yolox")
        self.device=str(cfg.get("person_device","auto")).lower();self.gpu_index=int(cfg.get("person_gpu_index",0))
        self.target_fps=int(cfg.get("person_gpu_fps",20))
        if self.device not in ("auto","gpu","cpu") or not 1<=self.target_fps<=30 or self.gpu_index<0:raise ValueError("사람 검출 장치/FPS 설정 오류")
        self.confidence=float(cfg.get("person_confidence",.45))
        if not math.isfinite(self.confidence) or not .2<=self.confidence<=.9:raise ValueError("person_confidence .2~.9")
        self.result={"count":None,"updated":0.,"error":"사람 감지 초기화 중","method":"초기화","boxes":[]}
        self.annotated=None;self.counter=VisitorCounter()
        self.result['total_count']=0
    def state(self):
        with self.lock:s=self.result.copy()
        age=time.monotonic()-s.pop("updated",0.)
        s["fresh"]=not s["error"] and age<3 and self.camera.status()["fresh"]
        s["age_ms"]=round(age*1000) if s["fresh"] else None
        if not s["fresh"]:s.update(count=None,boxes=[])
        return s
    def image(self):
        if not self.camera.status()["fresh"]:return None
        with self.lock:
            return self.annotated if not self.result["error"] and time.monotonic()-self.result["updated"]<3 else None
    def error(self,msg):
        with self.lock:
            self.annotated=None;self.result.update(count=None,updated=0.,error=msg,boxes=[])
    def run(self):
        try:
            import cv2 as cv
            import numpy as np
            use_yolo=self.backend=="yolox" or (self.backend=="auto" and MODEL.is_file())
            warning=""
            if use_yolo:
                try:
                    model=YoloPerson(cv,np,MODEL,self.confidence,self.device,self.gpu_index)
                    # Verify that forward and decoder actually run before claiming ready.
                    model.detect(np.zeros((640,640,3),dtype=np.uint8))
                except Exception as e:
                    print("[Person detection] YOLOX initialization/inference:",repr(e),flush=True)
                    if self.backend=="yolox" or self.device=="gpu":raise
                    warning="YOLOX 초기화 실패 · HOG 대체 동작 (콘솔 확인)"
                    model=HogPerson(cv,np);use_yolo=False
            else:
                if self.device=="gpu":raise RuntimeError("GPU requires YOLOX model; run --download")
                model=HogPerson(cv,np)
            gpu=bool(getattr(model,"gpu",False))
            warning=warning or getattr(model,"warning","")
            if not use_yolo and not warning:warning="YOLOX 모델 미설치 · HOG CPU" if self.backend=="auto" else ""
            with self.lock:self.result.update(method=model.method,model_ready=True,warning=warning,device="GPU" if gpu else "CPU",provider=getattr(model,"provider","CPU"))
            print("[Person detection]",model.method,warning,flush=True)
        except Exception as e:
            print("[Person detection] initialization error:",repr(e),flush=True)
            self.error("감지 초기화 실패: "+str(e)[:400]);return
        previous=0.;last_done=0.
        interval=1/self.target_fps if gpu else .35 if use_yolo else .65
        while not self.stop.is_set():
            started=time.monotonic()
            try:
                with self.camera.lock:jpg,stamp=self.camera.jpeg,self.camera.updated
                if not jpg or started-stamp>=3:
                    self.error("CCTV 영상 대기")
                elif stamp!=previous:
                    previous=stamp
                    frame=cv.imdecode(np.frombuffer(jpg,dtype=np.uint8),cv.IMREAD_COLOR)
                    if frame is None:raise RuntimeError("영상 디코딩 실패")
                    begin=time.monotonic();boxes=model.detect(frame);done=time.monotonic()
                    if done-stamp>=3:raise RuntimeError("검출 프레임 지연")
                    total=self.counter.update(boxes,stamp)
                    # Render on exactly the analyzed frame, never a newer
                    # camera frame with stale coordinates.
                    for b in boxes:
                        x1,y1,x2,y2=b["box"];score=b["confidence"]
                        label=f"PERSON #{b['track_id']}" if score is None else f"#{b['track_id']} PERSON {score*100:.0f}%"
                        cv.rectangle(frame,(x1,y1),(x2-1,y2-1),(65,245,85),2)
                        (tw,th),base=cv.getTextSize(label,cv.FONT_HERSHEY_SIMPLEX,.5,1)
                        top=max(0,y1-th-base-5)
                        cv.rectangle(frame,(x1,top),(min(frame.shape[1]-1,x1+tw+7),min(frame.shape[0]-1,top+th+base+5)),(65,245,85),-1)
                        cv.putText(frame,label,(x1+3,top+th+2),cv.FONT_HERSHEY_SIMPLEX,.5,(12,25,13),1,cv.LINE_AA)
                    ok,encoded=cv.imencode(".jpg",frame,[cv.IMWRITE_JPEG_QUALITY,80])
                    if not ok:raise RuntimeError("검출 영상 인코딩 실패")
                    fps=round(1/(done-last_done),1) if last_done and done>last_done else None
                    last_done=done
                    with self.lock:
                        self.annotated=encoded.tobytes()
                        self.result.update(count=len(boxes),total_count=total,boxes=boxes,updated=stamp,error="",infer_ms=round((done-begin)*1000),fps=fps)
            except Exception as e:self.error("사람 감지 오류: "+str(e)[:100])
            # Yield CPU between inference calls, even after a slow inference.
            self.stop.wait(max(.005 if gpu else .10,interval-(time.monotonic()-started)))

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--download",action="store_true");p.add_argument("--check",action="store_true");p.add_argument("--device",choices=("auto","gpu","cpu"),default="auto");p.add_argument("--gpu-index",type=int,default=0);args=p.parse_args()
    if args.download:download_model()
    if args.check:
        import cv2 as cv
        import numpy as np
        print("OpenCV:",cv.__version__,"Model:",MODEL,flush=True)
        print("SHA256:",sha256(MODEL),flush=True)
        model=YoloPerson(cv,np,MODEL,.45,args.device,args.gpu_index)
        started=time.monotonic()
        result=model.detect(np.zeros((640,640,3),dtype=np.uint8))
        print("YOLOX inference OK:",model.method,"blank-frame detections:",len(result),"ms:",round((time.monotonic()-started)*1000),flush=True)
    if not args.download and not args.check:p.print_help()

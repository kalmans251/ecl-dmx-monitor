"""207's original vertical EQ geometry and hue, with separate rhythm envelope."""
from colorsys import hsv_to_rgb
from groove import envelope

MODE=207
LEGACY=222

def eq_pulse(beat,fast,clock,confirmed_age=None):
    """One envelope per frame. Beat and transient contributions are max,
    not added. A weak clock accent is only present with a locked clock.
    Ages are seconds, relative to the audio being rendered.
    """
    main=0.
    if confirmed_age is not None:
        main=envelope(confirmed_age,.145,.025)
    elif beat.get("fresh"):
        age=beat.get("age_ms")
        if age is not None:main=envelope(age/1000,.145,.025)
    attacks=[0.,0.,0.]
    if fast.get("fresh"):
        strengths=fast.get("learned",fast.get("strength",[0.,0.,0.]))
        for i,(a,t,length) in enumerate(zip(strengths,fast.get("ages",[None]*3),(.105,.085,.065))):
            attacks[i]=min(1.,max(0.,a))*envelope(t,length,.025)
    low,mid,high=attacks
    # A previously observed onset at the same source time already provides
    # the visual attack. Do not sum a second full brightness pulse.
    if confirmed_age is not None and confirmed_age>=.055 and fast.get("fresh"):
        if any(t is not None and abs(t-confirmed_age)<=.055 for t in fast.get("ages",[])):
            main=min(main,max(attacks))
    # Short weak accents maintain the beat flow without an extra full flash.
    sway=0.
    if clock.get("locked"):
        phase=clock.get("phase",0.)
        sway=.12*max(0.,1-phase/.22)
        if clock.get("holdover"):sway*=.5
    return min(1.,max(main,low*.95,mid*.70,high*.45,sway))

def eq207_color(x,y,bands,pulse):
    if not pulse or len(bands)!=10:return (0.,0.,0.,0.)
    level=max(0.,min(1.,bands[x]))
    if y>=int(level*5+.25):return (0.,0.,0.,0.)
    # Exactly the same hue, saturation, RGB-only geometry as legacy 207.
    r,g,b=hsv_to_rgb((.38-y*.07)%1,.9,pulse)
    return r,g,b,0.

def confirmed_age_at(events,target):
    """Use only real neural source timestamps available before playback.
    No assumed tempo events and no future (relative to target) beat.
    """
    for stamp in reversed(events):
        if stamp<=target:
            age=target-stamp
            return age if age<=.145 else None
    return None

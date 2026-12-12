"""Original 207 EQ geometry and beat-only envelope, with optional quiet half-beat accents."""
from colorsys import hsv_to_rgb

BEAT_LENGTH=.220
MODE=207
LEGACY=222

def eq_pulse(beat,fast,clock,confirmed_age=None,extra_bass=False):
    """Default: the original 220ms decay, one pulse per AI beat.

    Buffered audio passes a confirmed beat age at the actual playback source
    time. Direct audio uses the original AI visual pulse (including its
    existing one-beat prediction). No independent clock or spectral pulse
    triggers a flash by default.
    """
    age=confirmed_age
    if age is None and beat.get("fresh") and beat.get("count"):
        ms=beat.get("age_ms")
        if ms is not None:age=ms/1000
    main=(1-age/BEAT_LENGTH)**.65 if age is not None and 0<=age<BEAT_LENGTH else 0.
    if not extra_bass or not fast.get("fresh") or not clock.get("locked") or clock.get("holdover"):
        return main
    # Optional: a strong *observed* low-frequency attack near the half beat.
    # Reject mid/high attacks, quarter subdivisions, weak bass and free-running
    # clock ticks. No extra flash at a main beat, no sum of envelopes.
    ages=fast.get("ages",[None]*3)
    strengths=fast.get("strength",[0.]*3)
    onset=ages[0];strength=strengths[0]
    bpm=clock.get("bpm")
    if onset is None or not 0<=onset<.070 or strength<.82 or not bpm or not 55<=bpm<=150:
        return main
    period=60/bpm
    phase=(clock.get("phase",0.)-onset/period)%1
    if abs(phase-.5)*period>.035:
        return main
    accent=.42*strength*(1-onset/.070)**.65
    return max(main,accent)

def eq207_color(x,y,bands,pulse):
    if not pulse or len(bands)!=10:return (0.,0.,0.,0.)
    level=max(0.,min(1.,bands[x]))
    if y>=int(level*5+.25):return (0.,0.,0.,0.)
    r,g,b=hsv_to_rgb((.38-y*.07)%1,.9,pulse)
    return r,g,b,0.

def confirmed_age_at(events,target):
    for stamp in reversed(events):
        if stamp<=target:
            age=target-stamp
            return age if age<BEAT_LENGTH else None
    return None

"""Local PCM handoff for a future speaker transport. Never writes audio to disk."""
import threading
import time
from collections import deque


class SpeakerFeed:
    def __init__(self):
        self._frames = deque(maxlen=3)
        self._lock = threading.Lock()
        self._until = 0
        self._updated = 0
        self._format = None

    def permit(self, enabled):
        with self._lock:
            # Stop if the operation worker stops updating.
            self._until = time.monotonic() + 1 if enabled else 0
            if not enabled:
                self._frames.clear()

    def push(self, pcm, rate, channels):
        with self._lock:
            now = time.monotonic()
            if self._format != (rate, channels):
                self._frames.clear()
            self._format = (rate, channels)
            self._updated = now
            if now < self._until:
                self._frames.append((now, pcm, rate, channels))

    def take(self):
        """Nonblocking. Return (S16LE interleaved bytes, Hz, channels) or None."""
        with self._lock:
            now = time.monotonic()
            if now >= self._until:
                self._frames.clear()
            while self._frames:
                stamp, *frame = self._frames.popleft()
                if now - stamp < 0.15:
                    return tuple(frame)
        return None

    def state(self):
        with self._lock:
            now = time.monotonic()
            rate, channels = self._format or (0, 0)
            return dict(input_fresh=bool(self._updated and now-self._updated < .5),
                        permitted=now < self._until, rate=rate, channels=channels,
                        transport='unconfigured', transmitting=False)

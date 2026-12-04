"""Jarvis speech output using Piper.

Choose between two backends automatically. PiperProcess runs piper-tts in process, tracks
when each phrase finishes synthesis and how much audio has played, and detects the end of
speech even when the next phrase is slow to synthesize. PiperCLI pipes audio from the
piper executable and estimates completion from inactivity, which can be inaccurate for
slow voices.

For screen synchronization, speak(text, on_start=f) calls f() when the first sound for the
text reaches the speaker. The queue plays blocks in order. PiperProcess supports this
timing. PiperCLI calls f() immediately, so callers should speak one block at a time (see
morning_routine.py).
"""

import array
import heapq
import json
import math
import os
import queue
import select
import subprocess
import threading
import time

from config import PIPER_EXEC,PIPER_MODEL
from events import bus,emit
from utils import clear_text_for_voice

# Latency from aplay until sound actually comes out of the speaker.
ALSA_MARGIN = 0.3

# Speech volume (for interface reactivity): analysis window, delay before the
# sound reaches the speaker, and RMS value counted as "maximum volume".
WINDOW_LEVEL = 0.04
DELAY_VISUAL = 0.12
LEVEL_REFERENCE = 7000.0

# If there is no progress (no new audio and no completed phrase) for this
# long, stop waiting (this only guards against a stall).
WITHOUT_PROGRESS_MAX = 90.0
PLAYBACK_STALL_TIMEOUT = 4.0


def _model_rate():
    """Read the voice sample rate from .onnx.json, defaulting to 22050."""

    try:

        with open(PIPER_MODEL + ".json",encoding="utf-8") as f:
            return int(json.load(f)["audio"]["sample_rate"])

    except Exception:

        return 22050


def _open_aplay(rate):

    return subprocess.Popen(
        ["aplay","-r",str(rate),"-f","S16_LE","-c","1","-q"],
        stdin=subprocess.PIPE,
        bufsize=0,
        stderr=subprocess.DEVNULL
    )


def _write_audio(proc, data):
    """Bound the wait if the audio device stops draining the playback pipe."""
    fd = proc.stdin.fileno()
    os.set_blocking(fd, False)
    remaining = memoryview(data)
    deadline = time.monotonic() + PLAYBACK_STALL_TIMEOUT
    while remaining:
        timeout = deadline - time.monotonic()
        if timeout <= 0 or not select.select([], [fd], [], timeout)[1]:
            raise TimeoutError("Audio playback stopped accepting data")
        try:
            count = os.write(fd, remaining)
        except BlockingIOError:
            continue
        remaining = remaining[count:]
        deadline = time.monotonic() + PLAYBACK_STALL_TIMEOUT


def _close(proc):
    if not proc:
        return
    try:
        proc.terminate()
        proc.wait(timeout=2)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=2)
    except OSError:
        pass
    finally:
        if proc.stdin:
            try:
                proc.stdin.close()
            except (OSError, ValueError):
                pass


def _execute_action(action):
    """Run a synchronization callback without interrupting speech on failure."""

    try:
        action()
    except Exception as e:
        print(f"[!] Erro no callback da fala: {e}")


class PiperProcess:

    name = "Piper em process"
    supports_synchronization = True

    def __init__(self):

        if not os.path.exists(PIPER_MODEL):
            raise RuntimeError(f"modelo não encontrado: {PIPER_MODEL}")

        from piper import PiperVoice  # Let ImportError propagate to the caller

        self._voice = PiperVoice.load(PIPER_MODEL)

        self.rate = int(self._voice.config.sample_rate)
        self._bytes_per_second = self.rate * 2  # S16_LE, mono

        self._lock = threading.Lock()
        self._queue = queue.Queue()
        self._submitted = 0
        self._completed = 0
        self._playback_failed = False
        self.playing_until = 0.0
        self._last_progress = time.time()

        # Volume event schedule: (playback time, level 0..1).
        self._schedule = []
        self._cond = threading.Condition()
        threading.Thread(target=self._emit_levels,daemon=True).start()

        # Smoke test (and model warm-up): if the library version is
        # incompatible, fail HERE so Jarvis can use the
        # Piper executable instead of remaining silent.
        for _ in self._synthesize("Ready."):
            pass

        self.aplay = _open_aplay(self.rate)

        self._thread = threading.Thread(
            target=self._work,
            daemon=True
        )
        self._thread.start()

    def _synthesize(self,text):

        voice = self._voice

        if hasattr(voice,"synthesize_stream_raw"):

            try:
                yield from voice.synthesize_stream_raw(
                    text,
                    sentence_silence=0.2
                )
            except TypeError:
                yield from voice.synthesize_stream_raw(text)

        else:

            for chunk in voice.synthesize(text):
                yield chunk.audio_int16_bytes

    def _play(self,data,on_start=None):

        # The audio timeline and scheduled callbacks (card and level) must be set
        # BEFORE writing: write() blocks when aplay’s pipe is full and,
        # for a long phrase, returns only near the END of the chunk. Scheduling after
        # it would delay the card (and orb level) by several seconds.
        with self._lock:

            start_sound = max(time.time(),self.playing_until)

            self.playing_until = (
                start_sound + len(data) / self._bytes_per_second
            )

            self._last_progress = time.time()

        self._schedule_levels(data,start_sound)

        if on_start is not None:
            self._schedule_action(on_start,start_sound + DELAY_VISUAL)

        for attempt in range(2):

            try:

                _write_audio(self.aplay,data)

                break

            except (BrokenPipeError,OSError,ValueError):

                if attempt == 1:
                    raise

                print("[voice] Reopening audio playback.")
                _close(self.aplay)
                self.aplay = _open_aplay(self.rate)

        with self._lock:
            self._last_progress = time.time()

    def _schedule_action(self,action,instant):
        """Trigger the action when its corresponding sound plays."""

        wait = max(0.0,instant - time.time())

        timer = threading.Timer(wait,_execute_action,args=(action,))
        timer.daemon = True
        timer.start()

    def _schedule_levels(self,data,start_sound):
        """Compute RMS volume for each 40 ms window and schedule a level event for playback
        so the orb follows the voice. Only run when an interface is connected.
        """

        if not bus.has_clients():
            return

        samples = array.array("h")
        samples.frombytes(data[: len(data) // 2 * 2])

        size = max(1,int(self.rate * WINDOW_LEVEL))

        items = []

        for index in range(0,len(samples),size):

            block = samples[index:index + size]

            if not block:
                break

            rms = math.sqrt(sum(x * x for x in block) / len(block))

            instant = (
                start_sound
                + (index / self.rate)
                + DELAY_VISUAL
            )

            items.append((instant,min(1.0,rms / LEVEL_REFERENCE)))

        # At the end of the chunk, volume returns to zero.
        items.append((
            start_sound + len(data) / self._bytes_per_second + DELAY_VISUAL,
            0.0
        ))

        with self._cond:

            for item in items:
                heapq.heappush(self._schedule,item)

            self._cond.notify()

    def _emit_levels(self):

        while True:

            with self._cond:

                while not self._schedule:
                    self._cond.wait()

                instant,value = self._schedule[0]
                wait = instant - time.time()

                if wait > 0:
                    # can wake sooner if an earlier event arrives
                    self._cond.wait(timeout=wait)
                    continue

                heapq.heappop(self._schedule)

            emit("level",value=round(value,3))

    def _work(self):

        while True:

            item = self._queue.get()

            if item is None:
                return

            text,on_start = item
            pending = on_start

            try:

                for data in self._synthesize(text):
                    # the callback is scheduled inside _play, right at the start
                    action,pending = pending,None
                    self._play(data,action)

            except Exception as e:

                print(f"[!] Erro ao falar: {e}")
                with self._lock:
                    self._playback_failed = True
                    self.playing_until = time.time()

            finally:

                # Nothing played; keep the block’s card.
                if pending is not None:
                    _execute_action(pending)

                with self._lock:
                    self._completed += 1
                    self._last_progress = time.time()

    def speak(self,text,on_start=None):

        text = clear_text_for_voice(text)

        if not text:

            if on_start is not None:
                _execute_action(on_start)

            return

        with self._lock:
            self._submitted += 1
            self._last_progress = time.time()

        self._queue.put((text,on_start))

    def wait_end(self,margin=0.2):
        """Wait for all submitted phrases to finish synthesis and playback. Counting phrases
        prevents a gap during synthesis from being mistaken for completion.
        """

        completed = False
        while True:

            now = time.time()

            with self._lock:
                pending = self._submitted - self._completed
                end = self.playing_until
                stalled_for = now - self._last_progress

            if pending <= 0 and now >= end + ALSA_MARGIN:
                with self._lock:
                    completed = not self._playback_failed
                    self._playback_failed = False
                break

            if pending > 0 and stalled_for > WITHOUT_PROGRESS_MAX:
                print("[!] A voz parou de responder; seguindo em frente.")
                break

            if not self._thread.is_alive():
                break

            time.sleep(0.03)

        time.sleep(margin)
        return completed

    def stop(self):

        self._queue.put(None)
        _close(self.aplay)


class PiperCLI:
    """Pipe Piper CLI output through Python to aplay so Python can measure audio duration
    from the byte count and rate.
    """

    name = "Piper executável (reserva)"
    supports_synchronization = False

    # No new Piper audio for this long means it has finished.
    IDLE_END = 1.5

    # How long to wait for the first audio from a Piper phrase.
    WAIT_MAX_FIRST_AUDIO = 15.0

    def __init__(self):

        self.proc = None
        self.aplay = None
        self.rate = _model_rate()
        self._bytes_per_second = self.rate * 2
        self._lock = threading.Lock()
        self.playing_until = 0.0
        self.last_audio = 0.0
        self.last_request = 0.0
        self.start()

    def _alive(self):

        return bool(
            self.proc and self.proc.poll() is None
            and self.aplay and self.aplay.poll() is None
        )

    def _finish_processs(self):

        _close(self.proc)
        _close(self.aplay)

        self.proc = None
        self.aplay = None

    def start(self):

        if self._alive():
            return

        if not os.path.exists(PIPER_EXEC):
            print(f"[!] Piper não encontrado: {PIPER_EXEC}")
            return

        if not os.path.exists(PIPER_MODEL):
            print(f"[!] Modelo Piper não encontrado: {PIPER_MODEL}")
            return

        self._finish_processs()

        try:

            self.aplay = _open_aplay(self.rate)

            self.proc = subprocess.Popen(
                [PIPER_EXEC,"--model",PIPER_MODEL,"--output_raw"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE
            )

        except Exception as e:

            print(f"[!] Erro ao iniciar Piper: {e}")
            self._finish_processs()
            return

        threading.Thread(
            target=self._forward,
            args=(self.proc,self.aplay),
            daemon=True
        ).start()

    def _forward(self,piper,aplay):

        try:

            while True:

                data = piper.stdout.read1(8192)

                if not data:
                    break

                now = time.time()

                _write_audio(aplay,data)

                with self._lock:

                    self.playing_until = (
                        max(now,self.playing_until)
                        + len(data) / self._bytes_per_second
                    )

                    self.last_audio = time.time()

        except (OSError, ValueError) as error:
            print(f"[voice] Playback failed: {error}")
            _close(aplay)

    def speak(self,text,on_start=None):

        # There is no way to measure when each text starts, so trigger now. The caller
        # must speak one block at a time (supports_sync=False).
        if on_start is not None:
            _execute_action(on_start)

        text = clear_text_for_voice(text)

        if not text:
            return

        if not self._alive():
            self.start()

        if not self.proc:
            return

        try:

            with self._lock:
                self.last_request = time.time()

            self.proc.stdin.write((text + "\n").encode("utf-8"))
            self.proc.stdin.flush()

        except Exception as e:
            print(f"[!] Erro ao falar: {e}")
            self._finish_processs()

    def wait_end(self,margin=0.2):

        completed = False
        while True:

            now = time.time()

            with self._lock:
                end = self.playing_until
                last = self.last_audio
                request = self.last_request

            if not self._alive():
                break

            if request > last:

                if now - request > self.WAIT_MAX_FIRST_AUDIO:
                    break

            elif (
                now - last >= self.IDLE_END
                and now >= end + ALSA_MARGIN
            ):
                completed = True
                break

            time.sleep(0.03)

        time.sleep(margin)
        return completed

    def stop(self):

        self._finish_processs()


def PersistentPiper():
    """Select the best available speech backend."""

    try:

        voice = PiperProcess()

        print(f"✓ Voz: {voice.name} ({voice.rate} Hz)")

        return voice

    except Exception as e:

        print(
            f"[ℹ] Piper em process indisponível ({e}); "
            f"usando o executável do Piper."
        )

        voice = PiperCLI()

        print(f"✓ Voz: {voice.name} ({voice.rate} Hz)")

        return voice
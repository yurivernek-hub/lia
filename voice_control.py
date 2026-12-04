"""Central control of LIA's voice.

Background tasks can produce results or confirmation requests, and alarms or meeting
notices may also need to speak. Independent playback would overlap other messages or
interrupt the user.

Only the main loop thread speaks. Calls to speak() from another thread enqueue the phrase.
Producers call announce() to queue messages by priority. The loop calls deliver() while
waiting for the wake word after a quiet interval, or at the end of a turn before reopening
the microphone if the user is silent. It never delivers during user speech, an assistant
response, or an active confirmation.

VoiceController proxies speak(), wait_end(), stop(), and attributes such as
supports_synchronization so existing callers can use the voice directly.
"""

import heapq
import itertools
import math
import threading
import time
from array import array
from dataclasses import dataclass, field

import config
import microphone
from events import emit as _emit_event_bus

CONFIRMATION_PRIORITY = 0   # blocks a task waiting for a response
RESULT_PRIORITY = 1     # task finished
WARNING_PRIORITY = 2         # everything else (alarms, future reminders...)

# Tunable values from config.py; these are used if a setting is absent.
SILENCE_MINIMUM = getattr(config,"NOTIF_SILENCIO_SEGUNDOS",1.0)
VOICE_FACTOR = getattr(config,"NOTIF_FATOR_VOZ",2.5)
THRESHOLD_MINIMUM = getattr(config,"NOTIF_LIMIAR_MINIMO",800.0)
LISTENING_WINDOW = 0.5          # fresh listening window before speaking at turn end
WINDOW_BETWEEN_MESSAGES = 0.3


@dataclass
class Message:
    text: str = ""
    origin: str = "sistema"
    type: str = "notice"                  # warning | result | confirmation
    priority: int = WARNING_PRIORITY
    task_id: int = None
    title: str = None                   # title of the card in the interface
    created: float = field(default_factory=time.time)
    on_deliver: object = None           # callback(msg) after it is spoken
    execute: object = None              # callback(mic_stream): interativa
    valid: object = None                # callback() -> False = descartar


def _rms(data):
    """RMS volume of a 16-bit PCM audio block (bytes or array)."""

    if isinstance(data,(bytes,bytearray,memoryview)):

        samples = array("h")
        samples.frombytes(bytes(data)[: len(data) // 2 * 2])

        if not samples:
            return 0.0

        return math.sqrt(sum(x * x for x in samples) / len(samples))

    import numpy as np

    return float(np.sqrt(np.mean(np.asarray(data,dtype=np.float64) ** 2)))


class VoiceController:

    def __init__(self,voice,emit=None):

        self._voice = voice
        self._emit = emit if emit is not None else _emit_event_bus

        # Only this thread speaks aloud (created at startup by the main thread).
        self._owner_thread = threading.current_thread()

        self._queue = []
        self._seq = itertools.count()
        self._lock = threading.Lock()
        self._delivering = False

        self._last_sound = 0.0
        self.state = "ocioso"   # informational: idle | turn | conversation

    # ------------------------------------------------------------------
    # voice proxy
    # ------------------------------------------------------------------

    def _is_owner_thread(self):
        return threading.current_thread() is self._owner_thread

    def speak(self,text,**kwargs):

        if not self._is_owner_thread():

            # Another thread tried to speak; queue it instead.
            print(
                "[ℹ] Fala pedida fora da thread principal: "
                "indo pra fila de pendentes."
            )

            self.announce(text,origin="thread")

            return

        self._voice.speak(text,**kwargs)

    def wait_end(self,*args,**kwargs):

        if not self._is_owner_thread():
            return

        return self._voice.wait_end(*args,**kwargs)

    def stop(self):
        self._voice.stop()

    def __getattr__(self,name):

        # supports_sync, rate, name, and other attributes come from the real voice.
        return getattr(self._voice,name)

    # ------------------------------------------------------------------
    # pending queue
    # ------------------------------------------------------------------

    def announce(
        self,
        text="",
        origin="sistema",
        type="notice",
        priority=None,
        task_id=None,
        on_deliver=None,
        execute=None,
        valid=None,
        title=None,
    ):
        """Safe to call from any thread. Always queue the message."""

        if priority is None:
            priority = WARNING_PRIORITY

        message = Message(
            text=text,
            origin=origin,
            type=type,
            priority=priority,
            task_id=task_id,
            on_deliver=on_deliver,
            execute=execute,
            valid=valid,
            title=title,
        )

        with self._lock:
            heapq.heappush(
                self._queue,
                (message.priority,next(self._seq),message)
            )

        return message

    def pending(self):

        with self._lock:
            return len(self._queue)

    def _remove(self,may_interact):
        """Return the next message. Interactive messages require a microphone."""

        with self._lock:

            deferred = []
            selected = None

            while self._queue:

                item = heapq.heappop(self._queue)
                message = item[2]

                if message.execute and not may_interact:
                    deferred.append(item)
                    continue

                selected = message
                break

            for item in deferred:
                heapq.heappush(self._queue,item)

        return selected

    # ------------------------------------------------------------------
    # sensor for "is the user speaking?"
    # ------------------------------------------------------------------

    def _threshold(self):

        noise = getattr(microphone,"NIVEL_RUIDO_AMBIENTE",0) or 0

        return max(THRESHOLD_MINIMUM,noise * VOICE_FACTOR)

    def sense(self,data):
        """The idle loop checks each microphone block. Sound above ambient noise may be
        someone speaking to LIA.
        """

        try:

            if _rms(data) > self._threshold():
                self._last_sound = time.monotonic()

        except Exception:
            pass

    def is_silent(self):
        return time.monotonic() - self._last_sound

    def _free(self,mic_stream,window):
        """Listen for the specified window in seconds. Return False if someone is speaking."""

        try:

            discard = getattr(microphone,"descartar_buffer",None)

            if discard:
                discard(mic_stream,extra=0.2)

            blocks = max(1,int(
                window * config.RATE / config.CHUNK
            ))

            threshold = self._threshold()

            for _ in range(blocks):

                data = mic_stream.read(
                    config.CHUNK,
                    exception_on_overflow=False
                )

                if _rms(data) > threshold:
                    self._last_sound = time.monotonic()
                    return False

            return True

        except Exception as e:

            print(f"[!] Não consegui checar o silêncio: {e}")

            return True

    # ------------------------------------------------------------------
    # delivery (main thread only, at safe points)
    # ------------------------------------------------------------------

    def should_deliver(self):
        """While waiting for the wake word, are messages pending and has it been quiet long enough?"""

        return (
            self.pending() > 0
            and not self._delivering
            and self.is_silent() >= SILENCE_MINIMUM
        )

    def deliver(
        self,
        mic_stream=None,
        oww_model=None,
        context="ocioso",
        state_final=None,
    ):
        """Speak pending messages individually and return the number delivered. Never raise
        an exception.

        In the idle context the loop has already listened via should_deliver(). At the end
        of a turn the microphone was closed during playback, so listen first. If the user
        is already speaking, let the main loop handle their speech.
        """

        if not self._is_owner_thread() or self._delivering:
            return 0

        if self.pending() == 0:
            return 0

        delivered = 0
        self._delivering = True

        try:

            if context != "ocioso" and mic_stream is not None:

                if not self._free(mic_stream,LISTENING_WINDOW):
                    return 0

            while True:

                message = self._remove(may_interact=mic_stream is not None)

                if message is None:
                    break

                if message.valid and not self._call(message.valid,True):
                    continue

                try:
                    self._speak_message(message,mic_stream)
                except Exception as e:
                    print(f"[!] Erro ao entregar mensagem: {e}")

                delivered += 1

                if message.on_deliver:
                    self._call(message.on_deliver,None,message)

                # The user may have started speaking while Lia was talking:
                # the others wait for the next opportunity.
                if (
                    self.pending() > 0
                    and mic_stream is not None
                    and not self._free(mic_stream,WINDOW_BETWEEN_MESSAGES)
                ):
                    break

        except Exception as e:

            print(f"[!] Erro na entrega de pendentes: {e}")

        finally:

            self._delivering = False

            if delivered:

                # The microphone picked up Lia’s own voice: discard it and require
                # silence before the next delivery.
                if mic_stream is not None:

                    discard = getattr(microphone,"descartar_buffer",None)

                    if discard:
                        try:
                            discard(mic_stream,extra=0.3)
                        except Exception:
                            pass

                if oww_model is not None:
                    try:
                        oww_model.reset()
                    except Exception:
                        pass

                self._last_sound = time.monotonic()

                if state_final:
                    self._emit("state",state=state_final)

        return delivered

    def _speak_message(self,message,mic_stream):

        if message.execute:

            # Interactive (confirmation): Lia speaks and listens herself.
            message.execute(mic_stream)

            return

        print(f"\n[📣 {message.origin}] {message.text}")

        # The card uses the user’s latest speech as its title: a spontaneous
        # warning must not appear beneath an older question.
        self._emit("user_speech",text=message.title or "Lia")

        self._emit("state",state="speaking")
        self._emit("response_end",text=message.text)

        self._voice.speak(message.text)
        self._voice.wait_end()

        # Lia finished announcing a task result: the panel removes its
        # graph now (only after the speech, never before).
        if message.type == "result" and message.task_id is not None:
            self._emit("task",id=message.task_id,state="spoken")

    @staticmethod
    def _call(function,default,*args):

        try:
            return function(*args)
        except Exception as e:
            print(f"[!] Erro em callback da fila de voz: {e}")
            return default
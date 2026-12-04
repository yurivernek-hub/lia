import time
import wave
from collections import deque

import numpy as np
import pyaudio

from config import FORMAT,CHANNELS,RATE,CHUNK
from events import emit

# End of speech: silence is measured relative to the volume of
# YOUR voice (not just ambient noise), and a single click does not
# delay the end; sustained speech is required to reset the silence counter.
SPEECH_SILENCE_FRACTION = 0.22
VOICE_BLOCKS_TO_RESET = 1.2

# Calibrated at runtime (jarvisb.py assigns this attribute).
LEVEL_NOISE_ENVIRONMENT = 0.0


def energy_block(pcm):
    """Mean block energy after removing the DC offset, a constant shift from zero found in
    some microphones.
    """

    return float(np.abs(pcm - pcm.mean()).mean())


def measure_noise_environment(stream,seconds=1.0,warmup=0.5):

    # Discard the first few warm-up seconds: right after opening the
    # stream, clicks/noise can inflate the calibration reading.
    for _ in range(int((RATE / CHUNK) * warmup)):
        stream.read(CHUNK,exception_on_overflow=False)

    energies = []
    peaks = []
    dcs = []
    count = int((RATE / CHUNK) * seconds)

    for _ in range(count):

        data = stream.read(
            CHUNK,
            exception_on_overflow=False
        )

        pcm = np.frombuffer(
            data,
            dtype=np.int16
        ).astype(np.float32)

        energies.append(energy_block(pcm))
        peaks.append(float(np.abs(pcm).max()))
        dcs.append(float(pcm.mean()))

    if warmup > 0:

        print(
            f"[🎙 Diagnóstico mic: pico {max(peaks):.0f}/32767 | "
            f"offset DC médio {np.mean(dcs):.0f}]"
        )

    return float(np.median(energies))


def discard_buffer(stream,extra=0.2):
    """Discard microphone audio buffered during Jarvis playback and an extra interval for
    reverberation before listening.
    """

    try:

        for _ in range(400):

            if stream.get_read_available() < CHUNK:
                break

            stream.read(CHUNK,exception_on_overflow=False)

        for _ in range(int((RATE / CHUNK) * extra)):
            stream.read(CHUNK,exception_on_overflow=False)

    except Exception:
        pass


def level_normalized(energy):
    """Block energy above ambient noise, from 0 to 1."""

    return max(0.0,min(1.0,(energy - LEVEL_NOISE_ENVIRONMENT) / 3000.0))


def record_command_pyaudio(
    stream,
    timeout_start=5.0,
    silence_max=1.8,
    interrupt=None,
    discard_start=0.2
):

    discard_buffer(stream,discard_start)

    threshold_start = max(
        LEVEL_NOISE_ENVIRONMENT * 1.65,
        LEVEL_NOISE_ENVIRONMENT + 250.0
    )

    threshold_silence = max(
        LEVEL_NOISE_ENVIRONMENT * 1.12,
        LEVEL_NOISE_ENVIRONMENT + 80.0
    )

    # Never let the thresholds exceed what the microphone can
    # capture (int16 tops out at 32767), or speech could never exceed them.
    threshold_start = min(threshold_start,12000.0)
    threshold_silence = min(threshold_silence,threshold_start * 0.7)

    print(
        f"\n[🎙 Ruído: {LEVEL_NOISE_ENVIRONMENT:.0f} | "
        f"Início: {threshold_start:.0f} | "
        f"Silêncio: {threshold_silence:.0f}]"
    )

    frames = []
    pre_buffer = deque(maxlen=4)

    # Energy from real speech blocks (above the start threshold):
    # this capture’s reference level for your voice.
    energies_speech = []
    blocks_voice = 0

    start = time.perf_counter()
    start_silence = None
    speaking = False
    blocks_speech = 0

    while True:

        data = stream.read(
            CHUNK,
            exception_on_overflow=False
        )

        pcm = np.frombuffer(
            data,
            dtype=np.int16
        ).astype(np.float32)

        # Allow capture to be cancelled externally (for example, by the interface button).
        if interrupt and interrupt():
            return None

        energy = energy_block(pcm)
        now = time.perf_counter()

        emit("level",value=round(level_normalized(energy),3))

        if not speaking:

            pre_buffer.append(data)

            if energy >= threshold_start:
                blocks_speech += 1
            else:
                blocks_speech = 0

            # Three consecutive blocks (about 90 ms each): a single noise spike
            # is not enough to trigger capture.
            if blocks_speech >= 3:

                speaking = True
                start_silence = None
                energies_speech.append(energy)
                blocks_voice = VOICE_BLOCKS_TO_RESET

                frames.extend(pre_buffer)
                pre_buffer.clear()

                print("\n🗣 [Capturando...]")

            if now - start >= timeout_start:
                return None

        else:

            frames.append(data)

            if energy >= threshold_start:
                energies_speech.append(energy)

            # Reference = typical speech volume (80th percentile); below
            # a fraction of that level counts as silence, even in a noisy environment.
            sorted_values = sorted(energies_speech)
            reference = sorted_values[int(len(sorted_values) * 0.8)]

            threshold_end = max(
                threshold_silence,
                reference * SPEECH_SILENCE_FRACTION
            )

            if energy >= threshold_end:
                blocks_voice += 1
            else:
                blocks_voice = 0

            if blocks_voice >= VOICE_BLOCKS_TO_RESET:

                # Sustained voice: still speaking.
                start_silence = None

            else:

                if start_silence is None:
                    start_silence = now

                elif now - start_silence >= silence_max:
                    break

    if not frames:
        return None

    file_wav = "/tmp/jarvisb_comando.wav"

    with wave.open(file_wav,"wb") as wf:

        wf.setnchannels(CHANNELS)
        wf.setsampwidth(
            pyaudio.get_sample_size(FORMAT)
        )
        wf.setframerate(RATE)
        wf.writeframes(
            b"".join(frames)
        )

    return file_wav
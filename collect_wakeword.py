"""Collect local Hey Lia recordings for OpenWakeWord fine-tuning."""

from datetime import datetime
import os
from pathlib import Path
import wave

import numpy as np
import pyaudio


RATE = 16000
CHUNK = 1024
CHANNELS = 1
FORMAT = pyaudio.paInt16
DURATION = 2.5
TRAINING_SAMPLES = 30
VALIDATION_SAMPLES = 10
MAX_ATTEMPTS_PER_SAMPLE = 3
FOLDER_DATA = Path.home() / ".cache/jarvisb-wakeword/output/hey_lia"


def record_sample(stream, destination):
    input(
        f"Enter para gravar {destination.name}; diga 'Hey, Lia' uma vez: "
    )

    print("Gravando agora...",flush=True)
    stream.start_stream()

    try:
        blocks = [
            stream.read(CHUNK,exception_on_overflow=False)
            for _ in range(round(RATE * DURATION / CHUNK))
        ]
    finally:
        stream.stop_stream()

    audio = np.frombuffer(b"".join(blocks),dtype=np.int16)
    audio_int32 = audio.astype(np.int32)
    peak = int(np.max(np.abs(audio_int32)))
    samples_clipped = int(np.count_nonzero(
        (audio == np.iinfo(np.int16).max)
        | (audio == np.iinfo(np.int16).min)
    ))

    print(
        f"Nível gravado: pico {peak}/32767; "
        f"amostras saturadas: {samples_clipped}",
        flush=True
    )

    if peak < 500:
        print("Áudio muito baixo; confira se o microfone correto está ativo.")
        return False

    if samples_clipped >= 8:
        print(
            "Áudio clipado. Reduza o ganho de entrada do microfone "
            "no pavucontrol/alsamixer e tente novamente."
        )
        return False

    with wave.open(str(destination),"wb") as file:
        file.setnchannels(CHANNELS)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes(audio.tobytes())

    print(f"Salvo: {destination.name} (pico {peak}/32767)")
    return True


def record_group(audio_stream,name_folder,count,prefix):
    destination = FOLDER_DATA / name_folder
    destination.mkdir(parents=True,exist_ok=True)

    for index in range(1,count + 1):
        name = f"user_{prefix}_{index:03d}.wav"
        path = destination / name

        for _ in range(MAX_ATTEMPTS_PER_SAMPLE):
            if record_sample(audio_stream,path):
                break
        else:
            raise RuntimeError(
                f"Não consegui gravar {name} após "
                f"{MAX_ATTEMPTS_PER_SAMPLE} tentativas; "
                "a coleta foi encerrada."
            )


def main():
    identifier = datetime.now().strftime("%Y%m%d_%H%M%S")
    audio = pyaudio.PyAudio()
    stream = None

    try:
        stream = audio.open(
            format=FORMAT,
            channels=CHANNELS,
            rate=RATE,
            input=True,
            frames_per_buffer=CHUNK,
            start=False
        )

        print(
            f"As gravações ficam somente em {FOLDER_DATA}. "
            "Fale naturalmente, variando um pouco distância e volume. "
            "Cada gravação deve conter apenas 'Hey, Lia'."
        )

        print(f"\nTreino: {TRAINING_SAMPLES} gravações")
        record_group(
            stream,
            "positive_train",
            TRAINING_SAMPLES,
            f"{identifier}_train"
        )

        print(f"\nValidação: {VALIDATION_SAMPLES} gravações diferentes")
        record_group(
            stream,
            "positive_test",
            VALIDATION_SAMPLES,
            f"{identifier}_test"
        )

    except KeyboardInterrupt:
        print("\nColeta interrompida; as amostras já salvas foram mantidas.")

    except RuntimeError as error:
        print(f"\n[!] {error}")

    finally:
        if stream is not None:
            stream.close()
        audio.terminate()


if __name__ == "__main__":
    main()
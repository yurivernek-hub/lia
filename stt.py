"""Speech recognition using Whisper hosted by Groq. Reuse the LLM client and API key. Only
the groq package is required.
"""

import os

import groq

import llm
from config import GROQ_STT_MODEL,LANGUAGE_STT
from events import emit

PROMPT_DEFAULT = (
    "Natural spoken conversation. "
    "Recognize questions and commands correctly."
)


def transcribe(path_audio,prompt=None):
    """Send the audio file to Groq Whisper and return its transcription. On failure, print
    and report the error to the interface and return an empty string.
    """

    try:

        with open(path_audio,"rb") as f:
            data = f.read()

        parameters = {
            "file": (os.path.basename(path_audio),data),
            "model": GROQ_STT_MODEL,
            "language": LANGUAGE_STT,
            "response_format": "text",
            "temperature": 0.0,
        }

        if prompt:
            parameters["prompt"] = prompt

        response = llm.GROQ_CLIENT.audio.transcriptions.create(
            **parameters
        )

        return str(response).strip()

    except groq.RateLimitError:

        print("\n[!] Limite de uso do Whisper no Groq atingido.")
        emit("state",state="error",message="Groq limit reached.")

    except groq.AuthenticationError as e:

        print(f"\n[!] Chave do Groq recusada na transcrição: {e}")
        emit("state",state="error",message="Invalid Groq key.")

    except Exception as e:

        print(f"\n[!] Erro na transcrição (Groq): {e}")
        emit("state",state="error",message="Transcription failed.")

    return ""
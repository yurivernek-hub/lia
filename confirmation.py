"""Voice or button confirmation for sudo commands.

Foreground tasks and background tasks share the same question. Background requests wait in
the message queue until an appropriate moment. The caller ensures that only the main
thread speaks and listens.
"""

import os
import re

from memory import address_suffix
import stt
from microphone import record_command_pyaudio
from utils import normalize_text
from config import SILENCE_END_CONFIRMATION
from events import emit,bus
from task import Confirmer,YES,NOT,WITHOUT_RESPONSE


def _transcribe_confirmation(file):

    text = stt.transcribe(file)

    if os.path.exists(file):
        os.remove(file)

    return text


class VoiceConfirmer(Confirmer):
    """Ask aloud and wait for a voice response or an interface button."""

    def __init__(self,voice,mic_stream,prefix=""):

        self.voice = voice
        self.mic_stream = mic_stream
        self.prefix = prefix

    def confirm(self,tool,description,args):

        voice = self.voice

        bus.clear_decision()

        emit(
            "confirmation",
            tool=tool,
            description=description,
            args=args
        )

        voice.speak(
            f"{self.prefix}May I {description}{address_suffix()}? "
            "Say yes to confirm."
        )
        voice.wait_end()

        print("\n🎙 Aguardando confirmação...")

        # The decision can come from either the interface button or voice input.
        decision_button = bus.get_decision()
        file_confirmation = None

        if not decision_button:

            file_confirmation = record_command_pyaudio(
                self.mic_stream,
                timeout_start=6.0,
                silence_max=SILENCE_END_CONFIRMATION,
                interrupt=bus.has_decision
            )

            decision_button = bus.get_decision()

        if not file_confirmation and not decision_button:
            return WITHOUT_RESPONSE

        if decision_button:

            text_confirmation = (
                "yes" if decision_button == "confirm" else "cancel"
            )

            if file_confirmation and os.path.exists(file_confirmation):
                os.remove(file_confirmation)

        else:

            text_confirmation = _transcribe_confirmation(file_confirmation)

        print(f"\n> (confirmação) {text_confirmation}\n")

        text_normalized = normalize_text(text_confirmation)
        words_spoken = re.findall(r"[a-z']+",text_normalized)

        words_affirmative = {
            "yes","yeah","yep","yup","sure","confirm","confirmed",
            "proceed","affirmative","correct","okay","ok","approved",
            "go","do"
        }

        words_negative = {
            "no","not","nope","don't","dont","cancel","stop","never",
            "negative","wait","abort","nevermind"
        }

        # "no, don't do it" contains "do", so any negation takes precedence.
        authorized = (
            any(p in words_spoken for p in words_affirmative)
            and not any(p in words_spoken for p in words_negative)
        )

        return YES if authorized else NOT
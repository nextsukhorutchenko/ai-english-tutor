from faster_whisper import WhisperModel

from config import WHISPER_COMPUTE_TYPE, WHISPER_DEVICE, WHISPER_MODEL
from logging_utils import get_logger


_model = None
model = None  # Backward compatibility for test_setup imports.
_LOG = get_logger(__name__)


def get_model():
    global _model, model
    if _model is not None:
        return _model
    try:
        _model = WhisperModel(WHISPER_MODEL, device=WHISPER_DEVICE, compute_type=WHISPER_COMPUTE_TYPE)
    except Exception as e:
        _LOG.warning("whisper_model_load_failed error=%s", e)
        _model = None
    model = _model
    return _model


def speech_to_text(file_path, initial_prompt="Hello, I want to practice English."):
    local_model = get_model()
    if not local_model:
        return ""

    segments, _ = local_model.transcribe(file_path, beam_size=5, initial_prompt=initial_prompt)
    text = "".join(segment.text for segment in segments).strip()
    return text

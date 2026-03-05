import edge_tts
import asyncio
import os

VOICE = "en-US-AriaNeural"  # Natural-sounding English female voice

async def text_to_speech(text, output_path="temp_audio/response.mp3"):
    """Convert text to speech using edge-tts (free, high quality)"""
    os.makedirs("temp_audio", exist_ok=True)
    communicate = edge_tts.Communicate(text, VOICE)
    await communicate.save(output_path)
    return output_path

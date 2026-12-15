import subprocess
from mlx_audio.tts.generate import generate_audio

MODEL_ID = "mlx-community/Kokoro-82M-bf16"
VOICE = "af_heart"


def speak_plant_answer(text: str, out_prefix: str = "plant_reply") -> None:
  # Keep spoken text short so audio stays fast and non-intrusive during research
  generate_audio(
      text=text,
      model=MODEL_ID,
      voice=VOICE,
      speed=1.0,
      file_prefix=out_prefix,
  )
  # Play the saved WAV file on macOS
  subprocess.run(["afplay", f"{out_prefix}_000.wav"], check=False)


if __name__ == "__main__":
  sample_answer = (
      "Neem trees prefer full sun, warm temperatures, and sandy or loamy soil"
      " with good drainage."
  )
  speak_plant_answer(sample_answer)
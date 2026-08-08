from pathlib import Path

import soundfile as sf
from kokoro import KPipeline

root = Path(__file__).resolve().parent
print("Downloading Kokoro-82M model and the Michael voice on first run...")
pipeline = KPipeline(lang_code="a")
generator = pipeline(
    "In nineteen forty two, the United States approved a secret plan to turn a million bats into weapons.",
    voice="am_michael",
    speed=0.95,
)
for index, (_, _, audio) in enumerate(generator):
    output = root / f"kokoro-first-test-{index + 1}.wav"
    sf.write(output, audio, 24000)
    print(f"Created: {output}")

print("Kokoro is ready. You can now start FYT Studio with start-fyt.ps1.")

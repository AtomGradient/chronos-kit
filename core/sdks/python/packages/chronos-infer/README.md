# Chronos Infer

Run a language model on a Mac, an iPhone, a Windows or Linux PC, or an
Arm Linux board. Chronos runs inference locally. You can add image questions,
speech recognition and speech synthesis where the device supports them.

## Choose a target

| Device | Inference backend | Tasks | Integration |
| --- | --- | --- | --- |
| Mac with Apple silicon | Metal or CPU | Text, plus images and speech on Metal | Python, Swift, C, C++ |
| iPhone or iPad with arm64 | Metal | Text, images and speech | Swift, C, C++ |
| Windows x86-64 | CPU or Intel OpenVINO | Text, plus speech on OpenVINO | Python, C, C++ |
| Linux x86-64 | CPU or Intel OpenVINO | Text, plus speech on OpenVINO | Python, C, C++ |
| Linux arm64 | Arm NEON CPU | Text | Python, C, C++ |

Speech includes transcription and synthesis. The watchOS package provides
on-device learning only. It does not run a model.

## Generate your first answer

Install the inference package in a fresh Python environment. The example
uses a local Qwen3.5 model on Apple silicon or a supported CPU.

```sh
python -m pip install chronos-infer==0.6.16
```

Model weights are separate. Place the complete `Qwen3.5-Chronos-0.8B-4bit` directory
in your working directory or change the path below. The session picks a backend
and prints its name alongside the answer.

```python
from chronos_infer import LLMSession

with LLMSession.open("./Qwen3.5-Chronos-0.8B-4bit", disable_thinking=True) as model:
    prompt = model.format_capsule_prompt(None, "What is the capital of Japan? Give only the city name.")
    print(model.generate(prompt, max_new_tokens=128).text.strip())
    print(model.info()["backend_name"])
```

Expect a city name such as `Tokyo` and the name of the active backend.
To select the CPU explicitly, pass `backend="cpu"` to `LLMSession.open`.
On a supported Intel build, use
`LLMSession.open_openvino("./Qwen3.5-Chronos-0.8B-OpenVINO-INT4")` with the
corresponding OpenVINO files.

## Use an image or speech model

Each Apple Metal example opens its own local model directory. Choose the
session for your input. The image example reads an image supplied with
the request.

```python
from chronos_infer import VLMSession

with VLMSession.open_apple("./Qwen3.5-Chronos-2B-VLM-4bit") as model:
    result = model.describe("What is printed on this sign?", image_path="sign.png")
    print(result.text)
```

For speech synthesis, the output contains floating-point PCM samples and
their sample rate.

```python
from chronos_infer import TTSSession

with TTSSession.open_apple("./Qwen3-Chronos-TTS-0.6B") as model:
    audio = model.synthesize("Your parcel has arrived.", voice_id="serena", language="english")
    print(len(audio.pcm), audio.sample_rate_hz)
```

For recognition, use a 16 kHz mono WAV with 16-bit PCM samples.

```python
import struct
import wave

from chronos_infer import ASRSession

with wave.open("speech.wav", "rb") as source:
    if (source.getframerate(), source.getnchannels(), source.getsampwidth()) != (16000, 1, 2):
        raise ValueError("Expected 16 kHz mono 16-bit PCM audio")
    pcm = source.readframes(source.getnframes())
samples = [value / 32768 for (value,) in struct.iter_unpack("<h", pcm)]
with ASRSession.open_apple("./Qwen3-Chronos-ASR-0.6B") as model:
    print(model.transcribe(samples, language="english").text)
```

For an Intel OpenVINO build, select `ASRSession.open_openvino` or
`TTSSession.open_openvino` and the matching OpenVINO model.
If you lower a session's `max_new_tokens`, set the same or a smaller
token limit on each request.

## What to expect from memory in 0.6.16

A visual model can answer questions about the image you supply. Text search
for images in long-term paged memory is outside this release's supported
scope. For stored facts, ask about a named entity. Unkeyed corrections and
retrieving two facts from separate stores with no shared terms are experimental.
When no records are selected, Split-Prefill continues with an empty capsule
on supported backends.

## Optional memory and migration

Install `chronos-learn==0.6.16` alongside `chronos-infer` to use
`ChronosBrain`. This example stores an observation and moves it to a
new directory. Use a fresh directory for the example and supply a private
passphrase when prompted.

```python
from getpass import getpass

from chronos_infer import ChronosBrain

passphrase = getpass("Bundle passphrase: ")

with ChronosBrain.open(
    "./Qwen3.5-Chronos-0.8B-4bit",
    v9rk_path="./Qwen3.5-Chronos-0.8B-4bit/chronos_coupling.v9rk",
    state_dir="./mem",
) as brain:
    brain.remember("Lab-7 cryogenic freezer setpoint is -80C.", topic="lab7_freezer")
    brain.save()
    reply = brain.ask("What is the Lab-7 freezer setpoint?")
    print(reply.answer)

    brain.export_bundle("./brain.chronos-bundle", passphrase=passphrase)

ChronosBrain.import_bundle("./brain.chronos-bundle", "./restored_mem", passphrase=passphrase)
```

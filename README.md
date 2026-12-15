# Chronos SDK 0.6.15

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
python -m pip install chronos-infer==0.6.15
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

Get the model files from [Hugging Face](https://huggingface.co/AtomGradient).
See the [model catalog](docs/releases/v9_phase1_lockless_models.v1.json)
and [Python inference examples](core/sdks/python/packages/chronos-infer/README.md)
for the image and speech interfaces.

## Integrate with your application

- For C11 and C++17, use the [native SDK archives](https://github.com/AtomGradient/chronos-kit/releases/tag/v0.6.15).
- For Swift, add `https://github.com/AtomGradient/chronos-kit.git` at
  version `0.6.15` in Swift Package Manager. Choose `ChronosInferKit`
  for inference, `ChronosLearnKit` for learning or `ChronosKit` for both.

## Optional on-device learning

The independent learning library lets an app keep observations between runs.
This example stores one reading, closes the session and reads it back.

```sh
python -m pip install chronos-learn==0.6.15
```

```python
from tempfile import TemporaryDirectory

from chronos_learn import ChronosMemory

with TemporaryDirectory() as state:
    with ChronosMemory(state_dir=state) as memory:
        memory.remember("Lab-7 freezer setpoint is -80C.", spatial_locus="lab7.freezer.setpoint")
        memory.save()
    with ChronosMemory(state_dir=state) as memory:
        memory.load()
        print(memory.ask("What is the Lab-7 freezer setpoint?").capsule)
```

The capsule contains the original observation. Use a persistent directory
instead of the temporary one when keeping data across runs. For structured
updates, supply a stable key for each independently changing property.

The [learning guide](core/sdks/python/packages/chronos-learn/README.md)
shows how to correct one property and withdraw the change.

# Problem 2: Hardware Q&A assistant for a Linux laptop

## Running it

    python -m hwqa                               # chat, no model needed
    python -m hwqa "is my ssd nvme?"             # single question

With a local model (needs [Ollama](https://ollama.com) and a model that supports tools):

    ollama pull qwen2.5:7b
    python -m hwqa --model qwen2.5:7b

The program itself uses only the standard library. Tests need `pip install -r requirements-dev.txt`,
then `python -m pytest -q`.

It uses `lscpu`, `lsblk`, `lspci` (package pciutils), `dmidecode` and optionally `nvidia-smi`.
Anything missing is reported in the answer rather than crashing.

## How a question is answered

    question --> model picks tools --> fixed command or /proc, /sys --> parser --> JSON
                                                                                  |
                          answer <-- numbers checked against JSON <-- model writes reply

Without a model, a keyword router picks the tools and a template writes the answer. The same
template is the fallback when the model is unreachable, calls no tool, or states a number that
is not in the tool output.

## Tools

`get_cpu`, `get_memory`, `get_storage`, `get_gpu`, `get_network`, `get_battery`, `get_system`.

None of them take parameters. The model can only choose a name, so there is nothing to
inject into. Arguments it sends anyway are ignored.

## Safety

- All commands are fixed tuples in `hwqa/runner.py`, the only place that starts a process.
- No shell. Binaries are looked up in system directories only, not the user's `PATH`.
- 8 second timeout, and a fixed `LC_ALL=C` so output is predictable.
- All commands are read-only.

## Root access

Only memory slot details (`dmidecode`) need root. The assistant runs as a normal user and
calls `sudo -n` for that one command. `deploy/hwqa.sudoers` allows exactly
`dmidecode -t memory` and nothing else. Without the rule you still get total and free RAM
from `/proc/meminfo`, and the assistant says it doesn't know the slot count or maximum.

A small root daemon would be the better choice for a packaged desktop app. For a CLI tool
one sudoers line is easier to review.

## Accuracy

- Missing values stay missing and are reported as unknown.
- The number check is deliberately strict: a correct but converted figure also gets
  replaced by the template. It does not check names or wording, so a model could still get
  a claim wrong without using any new number.
- Board-reported maximum RAM is often wrong, so the answer says to check the maker's spec.
- LPDDR or "Row Of Chips" memory is flagged as probably soldered.
- Temperatures, display, audio and so on have no tool, and the answer says so.

## Follow-ups

The assistant remembers the last tools used, so "how fast is it?" refers to the previous
subject, and the model also gets the last few turns. CPU, GPU, network and system data are
cached; memory, storage and battery are read again each time.

## Privacy

Nothing leaves the machine. The model client only accepts localhost addresses and ignores
proxy settings. There is no cloud fallback.

## Testing and limits

The tests cover the parsers, routing, follow-ups and the fact check, using sample
`dmidecode` output and a scripted stand-in for the model. Behaviour with a particular
model or laptop still needs checking on that setup.

Not handled: non-English questions, AMD video memory, multiple-GPU switching state.
The keyword router is simple and can misread unusual phrasing.

import json
from pathlib import Path

import pytest

from hwqa import answers, parsers, runner
from hwqa.assistant import CANT, Assistant, grounded
from hwqa.llm import Ollama

FIXTURE = (Path(__file__).parent / "fixtures" / "dmidecode_one_of_two.txt").read_text()


def memory():
    return {"usable_gb": 15.5, "available_gb": 9.2, "unavailable": [], **parsers.dmi_memory(FIXTURE)}


def fake_registry():
    return {
        "get_memory": (memory, "ram"),
        "get_gpu": (lambda: {"gpus": [{"vendor": "Intel Corporation", "model": "Iris Xe"}],
                             "unavailable": []}, "gpu"),
    }


def test_dmidecode_slots():
    m = parsers.dmi_memory(FIXTURE)
    assert (m["installed_gb"], m["total_slots"], m["free_slots"], m["max_supported_gb"]) == (16, 2, 1, 64)


def test_upgrade_answer():
    text = answers.memory(memory(), "can I add more ram?")
    assert "16 GB installed, using 1 of 2 slots" in text and "up to 32 GB" in text


def test_soldered_memory():
    m = parsers.dmi_memory(FIXTURE.replace("DDR4", "LPDDR5"))
    assert "soldered" in answers.memory({"available_gb": 1, **m}, "")


def test_without_root_it_says_it_does_not_know():
    text = answers.memory({"usable_gb": 7.6, "available_gb": 3.0}, "")
    assert "don't know the slot count" in text


@pytest.mark.parametrize("rota", [False, "0"])
def test_lsblk(rota):
    raw = json.dumps({"blockdevices": [
        {"name": "nvme0n1", "size": 512110190592, "type": "disk", "model": "X", "rota": rota, "tran": "nvme"},
        {"name": "sda", "size": "1000204886016", "type": "disk", "model": None, "rota": True, "tran": "sata"},
        {"name": "loop0", "size": 1, "type": "loop"}]})
    assert [d["kind"] for d in parsers.lsblk(raw)] == ["NVMe SSD", "SATA hard disk"]


def test_lspci():
    line = '00:02.0 "VGA compatible controller" "Intel Corporation" "Iris Xe Graphics" -r01 "Dell" "x"'
    assert parsers.lspci(line)[0]["model"] == "Iris Xe Graphics"


def test_only_listed_commands_run():
    with pytest.raises(KeyError):
        runner.run("rm -rf /")


def test_follow_ups():
    bot = Assistant(registry=fake_registry())
    assert "16 GB" in bot.ask("How much RAM do I have?")
    assert "Iris Xe" in bot.ask("and what about the GPU?")
    assert "Iris Xe" in bot.ask("how fast is it?")
    assert bot.ask("what's the weather?") == CANT
    assert bot.ask("what is the GPU temperature?") == CANT


class Scripted:
    def __init__(self, *replies):
        self.replies = list(replies)

    def chat(self, messages, tools):
        return self.replies.pop(0)


CALL = {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "get_memory", "arguments": {}}}]}


def say(text):
    return {"role": "assistant", "content": text}


def test_model_answer_that_matches_the_data_is_kept():
    bot = Assistant(Scripted(CALL, say("You have 16 GB in 1 of 2 slots.")), fake_registry())
    assert bot.ask("how much ram?") == "You have 16 GB in 1 of 2 slots."


def test_invented_number_is_replaced():
    bot = Assistant(Scripted(CALL, say("You have 128 GB.")), fake_registry())
    answer = bot.ask("how much ram?")
    assert "128" not in answer and "16 GB installed" in answer


def test_answer_without_tool_call_is_ignored():
    bot = Assistant(Scripted(say("You have 8 GB.")), fake_registry())
    assert "16 GB installed" in bot.ask("how much ram?")


def test_grounding():
    assert grounded("16 GB, 2 slots", {"a": 16, "b": 2})
    assert not grounded("32 GB", {"a": 16})


def test_remote_model_refused():
    with pytest.raises(ValueError):
        Ollama("m", url="http://example.com:11434")

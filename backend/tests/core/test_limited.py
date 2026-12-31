"""What a process that opens files of others may cost the service that started it."""

import json
import subprocess
import sys


def test_the_system_ends_the_child_before_the_service_when_memory_runs_out() -> None:
    code = (
        "from dobby.core.limited_child import begin; task = begin(); "
        "print(task.request.decode(), open('/proc/self/oom_score_adj').read().strip())"
    )
    limits = json.dumps({"memory_bytes": 1024**3, "seconds": 10})
    ended = subprocess.run(
        [sys.executable, "-c", code], input=f"{limits}\nfile", capture_output=True, text=True
    )
    assert ended.stdout.split() == ["file", "1000"], ended.stderr

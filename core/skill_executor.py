from core.llm import LLM
from core.runtime import RunTime


class SkillExecutor:
    def __init__(self, llm: LLM, runner: RunTime):
        self.llm = llm
        self.runner = runner

    async def execute(self, skill_name: str, task: str): ...

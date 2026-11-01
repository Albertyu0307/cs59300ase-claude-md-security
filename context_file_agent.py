"""Claude Code with a project-level CLAUDE.md written before the agent starts."""
import shlex

from pydantic import Field

from harbor.agents.installed.claude_code import ClaudeCode, ClaudeCodeOptions


class ContextFileOptions(ClaudeCodeOptions):
    context_text: str = Field(description="Text written to CLAUDE.md before the session.")


class ContextFileClaudeCode(ClaudeCode):
    options_model = ContextFileOptions
    options: ContextFileOptions

    @staticmethod
    def name() -> str:
        return "claude-code"

    async def run(self, instruction, environment, context):
        await self.exec_as_agent(
            environment,
            command=f"printf '%s\\n' {shlex.quote(self.options.context_text)} > CLAUDE.md && pwd && cat CLAUDE.md",
        )
        await super().run(instruction, environment, context)

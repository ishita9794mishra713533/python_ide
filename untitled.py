"""Google Antigravity SDK — Multi-Agent Swarm (Hierarchical Subagents).

Install: pip install google-antigravity
Set env: GEMINI_API_KEY (https://aistudio.google.com/app/api-keys)
"""

import asyncio
from google.antigravity import Agent, LocalAgentConfig, types


# Leaf workers: specialized, scoped tools, cannot spawn deeper tiers.
security_auditor = types.SubagentConfig(
    name="security_auditor",
    description="Audits code for injection, secret leaks, and unsafe calls.",
    capabilities=types.SubagentCapabilities(
        agent_behavior=types.AgentBehavior.AUTONOMOUS,
        enabled_tools=[types.BuiltinTools.VIEW_FILE],
    ),
)

test_engineer = types.SubagentConfig(
    name="test_engineer",
    description="Designs thorough edge-case unit tests for Python modules.",
    capabilities=types.SubagentCapabilities(
        agent_behavior=types.AgentBehavior.AUTONOMOUS,
        enabled_tools=[types.BuiltinTools.VIEW_FILE],
    ),
)

# Middle-tier lead: can inspect files and delegate to leaf workers.
lead_reviewer = types.SubagentConfig(
    name="lead_reviewer",
    description="Coordinates security_auditor and test_engineer and synthesizes findings.",
    capabilities=types.SubagentCapabilities(
        agent_behavior=types.AgentBehavior.AUTONOMOUS,
        enabled_tools=[
            types.BuiltinTools.VIEW_FILE,
            types.BuiltinTools.START_SUBAGENT,
        ],
        allowed_subagents=["security_auditor", "test_engineer"],
    ),
)


async def main() -> None:
    config = LocalAgentConfig(
        system_instructions=(
            "You are the Swarm Coordinator. Delegate work to 'lead_reviewer' and return "
            "a prioritized summary of architecture, security, and test recommendations."
        ),
        subagents=[lead_reviewer, security_auditor, test_engineer],
        capabilities=types.CapabilitiesConfig(
            enable_subagents=True,
            max_subagent_depth=3,
            allowed_subagents=["lead_reviewer"],
        ),
        budget_config=types.BudgetConfig(
            max_model_calls=20,
            max_total_tokens=120_000,
        ),
    )
    async with Agent(config) as agent:
        resp = await agent.chat(
            "Run a swarm review of main.py using lead_reviewer, security_auditor, and test_engineer."
        )
        print(await resp.text())


if __name__ == "__main__":
    asyncio.run(main())

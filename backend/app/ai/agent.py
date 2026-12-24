"""The assistant's reasoning loop, as a LangGraph state graph.

    START -> agent -> (tool calls?) -> tools -> agent -> ... -> END

The `agent` node asks the model for its next turn; the `tools` node runs any tool calls and
feeds the results back. The loop stops when the model answers without calling tools, or after
`MAX_STEPS` model calls so a confused model can't loop (and spend quota) forever.
History is loaded from PostgreSQL by the caller, so no LangGraph checkpointer is needed.
"""

import operator
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.ai.llm import LLMClient
from app.ai.messages import AssistantMessage, ChatMessage, ChatRequest, UserMessage
from app.ai.tools import Toolbox
from app.schemas.document import SearchResult

MAX_STEPS = 6
AGENT_NODE = "agent"
TOOLS_NODE = "tools"
STEP_LIMIT_ANSWER = "I couldn't finish that within my step limit. Please try a narrower question."


class AgentState(TypedDict):
    messages: Annotated[list[ChatMessage], operator.add]
    steps: int


@dataclass(frozen=True)
class AgentReply:
    text: str
    sources: list[SearchResult]
    action_ids: list[int]


class Assistant:
    def __init__(self, llm: LLMClient, toolbox: Toolbox, system_prompt: str) -> None:
        self._llm = llm
        self._toolbox = toolbox
        self._system_prompt = system_prompt
        self._graph = self._build_graph()

    def reply(self, history: Sequence[ChatMessage], question: str) -> AgentReply:
        start: AgentState = {"messages": [*history, UserMessage(question)], "steps": 0}
        final = self._graph.invoke(start)
        return AgentReply(
            text=_final_text(final["messages"][-1]),
            sources=list(self._toolbox.sources),
            action_ids=list(self._toolbox.action_ids),
        )

    def _build_graph(self) -> Any:
        graph = StateGraph(AgentState)
        graph.add_node(AGENT_NODE, self._call_model)
        graph.add_node(TOOLS_NODE, self._run_tools)
        graph.add_edge(START, AGENT_NODE)
        graph.add_conditional_edges(AGENT_NODE, _next_node, [TOOLS_NODE, END])
        graph.add_edge(TOOLS_NODE, AGENT_NODE)
        return graph.compile()

    def _call_model(self, state: AgentState) -> dict[str, Any]:
        request = ChatRequest(
            system=self._system_prompt,
            messages=tuple(state["messages"]),
            tools=self._toolbox.specs,
        )
        return {"messages": [self._llm.chat(request)], "steps": state["steps"] + 1}

    def _run_tools(self, state: AgentState) -> dict[str, Any]:
        last = state["messages"][-1]
        calls = last.tool_calls if isinstance(last, AssistantMessage) else ()
        return {"messages": [self._toolbox.run(call) for call in calls]}


def _next_node(state: AgentState) -> str:
    last = state["messages"][-1]
    wants_tools = isinstance(last, AssistantMessage) and last.wants_tools
    return TOOLS_NODE if wants_tools and state["steps"] < MAX_STEPS else END


def _final_text(last: ChatMessage) -> str:
    if not isinstance(last, AssistantMessage) or last.wants_tools or not last.text:
        return STEP_LIMIT_ANSWER
    return last.text

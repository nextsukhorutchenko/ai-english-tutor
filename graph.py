from typing import TypedDict

from agents import conversation_agent, grammar_agent, route_intent, vocabulary_agent
from curriculum_agent import generate_plan
from error_agent import analyze_error
from langgraph.graph import StateGraph


class AgentState(TypedDict, total=False):
    text: str
    route: str
    answer: str
    user_id: str
    intent: str
    level: str
    mistakes_count: int


def planner_node(state: AgentState):
    explicit = state.get("intent", "").strip()
    if explicit in {"vocab", "grammar", "talk", "check", "plan"}:
        return {"route": explicit}

    decision = route_intent(state.get("text", ""))
    return {"route": decision.route}


def vocab_node(state: AgentState):
    words = state.get("text", "").split()
    word = words[-1] if words else "hello"
    return {"answer": vocabulary_agent(word)}


def grammar_node(state: AgentState):
    level = state.get("level", "A2")
    return {"answer": grammar_agent(level=level)}


def conversation_node(state: AgentState):
    level = state.get("level", "A2")
    return {"answer": conversation_agent(state.get("text", ""), level=level)}


def check_node(state: AgentState):
    level = state.get("level", "A1")
    return {"answer": analyze_error(state.get("text", ""), level=level)}


def plan_node(state: AgentState):
    level = state.get("level", "A1")
    mistakes_count = int(state.get("mistakes_count", 0))
    return {"answer": generate_plan(level=level, mistakes_count=mistakes_count)}


graph = StateGraph(AgentState)
graph.add_node("planner", planner_node)
graph.add_node("vocab", vocab_node)
graph.add_node("grammar", grammar_node)
graph.add_node("talk", conversation_node)
graph.add_node("check", check_node)
graph.add_node("plan", plan_node)
graph.set_entry_point("planner")


def route_checker(state: AgentState):
    return state.get("route", "talk")


graph.add_conditional_edges(
    "planner",
    route_checker,
    {
        "vocab": "vocab",
        "grammar": "grammar",
        "talk": "talk",
        "check": "check",
        "plan": "plan",
    },
)

app = graph.compile()

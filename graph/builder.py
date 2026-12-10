"""Arma y compila el grafo del orquestador. Se llama UNA vez, en el arranque
de la app (api/app.py)."""

from __future__ import annotations

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from config import Settings
from graph.nodes.compose import fallback_template, make_compose_response, make_review_response
from graph.nodes.finalize import finalize, intake
from graph.nodes.reviews import make_review_documentation, make_review_identity, review_risk
from graph.nodes.tool_calls import (
    make_call_check_risk_lists,
    make_call_escalate_to_human,
    make_call_prepare_documentation,
    make_call_verify_identity,
)
from graph.policies import retry_policy
from graph.routing import (
    make_route_after_reply_review,
    route_after_documentation,
    route_after_identity,
    route_after_risk,
)
from graph.state import OnboardingState
from llm.router import LLMRouter


def build_graph(
    settings: Settings, llm_router: LLMRouter, checkpointer: BaseCheckpointSaver | None
) -> CompiledStateGraph:
    retry = retry_policy(settings)
    g = StateGraph(OnboardingState)

    g.add_node("intake", intake)
    # Nodos con dependencias externas: llevan RetryPolicy (429/503/5xx/timeout).
    g.add_node("call_verify_identity", make_call_verify_identity(settings), retry_policy=retry)
    g.add_node("call_check_risk_lists", make_call_check_risk_lists(settings), retry_policy=retry)
    g.add_node("call_prepare_documentation", make_call_prepare_documentation(settings), retry_policy=retry)
    g.add_node("compose_response", make_compose_response(settings, llm_router), retry_policy=retry)
    g.add_node("call_escalate_to_human", make_call_escalate_to_human(settings), retry_policy=retry)
    # Nodos determinísticos: sin reintentos.
    g.add_node("review_identity", make_review_identity(settings))
    g.add_node("review_risk", review_risk)
    g.add_node("review_documentation", make_review_documentation(settings))
    g.add_node("review_response", make_review_response(settings))
    g.add_node("fallback_template", fallback_template)
    g.add_node("finalize", finalize)

    g.add_edge(START, "intake")
    g.add_edge("intake", "call_verify_identity")
    g.add_edge("call_verify_identity", "review_identity")
    g.add_conditional_edges("review_identity", route_after_identity)
    g.add_edge("call_check_risk_lists", "review_risk")
    g.add_conditional_edges("review_risk", route_after_risk)
    g.add_edge("call_prepare_documentation", "review_documentation")
    g.add_conditional_edges("review_documentation", route_after_documentation)
    g.add_edge("compose_response", "review_response")
    g.add_conditional_edges("review_response", make_route_after_reply_review(settings))
    g.add_edge("fallback_template", "finalize")
    g.add_edge("call_escalate_to_human", "finalize")
    g.add_edge("finalize", END)

    return g.compile(checkpointer=checkpointer)

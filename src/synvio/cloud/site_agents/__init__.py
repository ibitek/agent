"""Kaelia site agents: Kaelia embedded on other websites and panels, able to run approved actions.

spec      what an agent is: instructions, model, budgets, allowed sites, actions and their rules
identity  who the agent is talking to, as vouched for by the host site (signed token) or its server
vault     encrypted per-agent secrets (API keys for actions, the identity signing secret)
actions   HTTP actions: request templates, identity binding, outbound safety, result trimming
runtime   one conversation turn: model with tools, policy per call, confirmations and approvals
service   owner API (/api/site-agents) and the public embed API (/api/embed/v1) used by the widget
"""

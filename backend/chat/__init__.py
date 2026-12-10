"""Chatbot with three modes (standard, deepdive, multitask) on LangGraph.

    START -> route_mode -+-> standard   create_agent, 3 tools
                         +-> deepdive   create_agent, 3 tools, more rounds
                         +-> multitask  planner -> approval -> specialists -> synthesizer -> verifier

One checkpointed thread per conversation; ``messages`` is shared, so the user can switch
mode in the middle of a conversation.
"""

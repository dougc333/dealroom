"""Errors of the Neo4j client."""


class GraphQueryTimeout(RuntimeError):
    """A Neo4j query ran past its time limit (the API answers 504)."""

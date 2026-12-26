"""Offering the apps through the server (spec: client-apps; change app-delivery, ADR 0026).

``packages`` reads and verifies the signed list and the files, ``service`` decides what is
available and starts fetching, ``jobs`` fetches from the project's release, ``authority`` is the
certificate of the operator, ``release_key`` the project's public key.
"""

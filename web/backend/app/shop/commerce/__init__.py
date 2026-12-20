"""Social Commerce Intelligence: unified connectors, catalog, inbox, analytics and agents.

This package sits on top of the existing shop channels, marketplaces, CRM, ads and shipping
modules. It does not replace them. New platforms are added by registering a Connector; the
shop core never imports a concrete platform SDK.
"""

from .router import install_commerce  # noqa: F401

"""Sign-in for the Security Valley CLI, with the same Clerk account as the website.

`securityvalley login` signs in through the browser with OAuth (PKCE), the way coding agents
sign in to the MCP server. The CLI then reaches memory only through the Security Valley API.
"""

from securityvalley.auth.credentials import (
    clear_credentials,
    get_credentials,
    is_authenticated,
    save_credentials,
)


__all__ = ["clear_credentials", "get_credentials", "is_authenticated", "save_credentials"]

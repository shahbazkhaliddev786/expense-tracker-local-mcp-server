def main() -> None:
    """Console-script entry point: run the MCP server over stdio."""
    from .server import mcp

    mcp.run()

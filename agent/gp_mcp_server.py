"""Local stdio MCP server for the OSHC demo's public GP directory."""

from mcp.server.fastmcp import FastMCP

from agent.booking_skill import load_gp_booking_followup
from agent.gp_appointments import find_clinics


server = FastMCP("oshc-gp-directory")
server.tool(
    name="find_oshc_gp_appointments",
    description=(
        "Find public Australian GP clinic information by campus, suburb or postcode. "
        "Use English labels such as Mandarin and mental health. Pass skipped names in "
        "excluded_doctors. Results may include published fees, doctor profiles and "
        "booking links; availability requires confirmation with the provider."
    ),
)(find_clinics)
server.prompt(name="gp-booking-followup")(load_gp_booking_followup)


if __name__ == "__main__":
    server.run(transport="stdio")

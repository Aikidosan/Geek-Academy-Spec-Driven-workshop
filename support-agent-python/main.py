import asyncio
import pathlib
import sys

from dotenv import load_dotenv

from app import renderer
from app.console_ui import (
    COLOR_CYAN,
    COLOR_DARK_YELLOW,
    COLOR_GRAY,
    COLOR_GREEN,
    COLOR_WHITE,
    COLOR_YELLOW,
    write_colored_line,
    write_section_title,
)
from app.processor import SupportRequestProcessor

load_dotenv(pathlib.Path(__file__).with_name(".env"))


async def main() -> int:
    try:
        processor = SupportRequestProcessor()
    except RuntimeError as ex:
        print(ex)
        return 1

    write_section_title("Customer Support — Request Processor", COLOR_CYAN)
    write_colored_line(
        "Paste a customer message, then end it with a line containing only '---'.",
        COLOR_GRAY,
    )
    write_colored_line("Type 'quit' on its own line to exit.", COLOR_GRAY)
    write_colored_line(
        "Features: human-in-the-loop (refunds), clarification flow, multi-agent review",
        COLOR_GRAY,
    )

    while True:
        write_section_title("Paste customer message (end with '---')", COLOR_CYAN)

        message = read_multiline_input()
        if message is None:
            break

        if not message.strip():
            continue

        result = await processor.process(
            message,
            human_approval_callback=human_approval_prompt,
            clarification_callback=clarification_prompt,
        )
        renderer.render(result)

    return 0


def human_approval_prompt(recommendation: str, draft_response: str) -> bool:
    """Show refund recommendation and ask the human operator to approve or reject."""
    write_section_title("HUMAN APPROVAL REQUIRED — Refund", COLOR_YELLOW)
    write_colored_line(recommendation, COLOR_WHITE)
    write_section_title("Proposed Customer Response", COLOR_GREEN)
    write_colored_line(draft_response, COLOR_GRAY)
    write_colored_line("\nApprove this refund? (y/n): ", COLOR_YELLOW)
    try:
        answer = input().strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    approved = answer in ("y", "yes")
    if approved:
        write_colored_line("[Approved — sending refund response]", COLOR_GREEN)
    else:
        write_colored_line("[Rejected — escalating to senior team instead]", COLOR_DARK_YELLOW)
    return approved


def clarification_prompt(clarification_question: str) -> str | None:
    """Show the clarification question and collect additional info from the customer."""
    write_section_title("CLARIFICATION NEEDED", COLOR_YELLOW)
    write_colored_line(clarification_question, COLOR_GRAY)
    write_section_title("Customer's additional info (end with '---', or just '---' to skip)", COLOR_CYAN)
    additional = read_multiline_input()
    if additional is None or not additional.strip():
        write_colored_line("[No additional info — proceeding with original message]", COLOR_DARK_YELLOW)
        return None
    write_colored_line("[Re-processing with additional context...]", COLOR_GREEN)
    return additional


def read_multiline_input() -> str | None:
    lines: list[str] = []
    while True:
        try:
            line = input()
        except (EOFError, KeyboardInterrupt):
            print()
            return None

        trimmed = line.strip()

        if not lines and trimmed.lower() == "quit":
            return None

        if trimmed == "---":
            break

        lines.append(line)

    return "\n".join(lines).strip()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

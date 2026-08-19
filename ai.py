import os
import json
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI
from openai.types.chat import (
    ChatCompletionMessageParam,
    ChatCompletionFunctionToolParam,
)

from database import db


load_dotenv()


# ==========================================================
# OMNIROUTE
# ==========================================================

OMNIROUTE_API_KEY = os.getenv("OMNIROUTE_API_KEY")

OMNIROUTE_BASE_URL = os.getenv(
    "OMNIROUTE_BASE_URL",
    "http://localhost:20128/v1"
)

OMNIROUTE_MODEL = os.getenv(
    "OMNIROUTE_MODEL",
    "whatsapp-free"
)

if not OMNIROUTE_API_KEY:
    raise ValueError(
        "OMNIROUTE_API_KEY missing! "
        "Please check your .env file."
    )


client = OpenAI(
    api_key=OMNIROUTE_API_KEY,
    base_url=OMNIROUTE_BASE_URL,
)


# ==========================================================
# RESTAURANT DATA
# ==========================================================

try:

    with open(
        "restaurant.json",
        "r",
        encoding="utf-8"
    ) as f:

        restaurant = json.load(f)

    _menu_lines = "\n".join(
        f"- {item['name']} : Rs. {item['price']}"
        for item in restaurant.get("menu", [])
    )

    SYSTEM_PROMPT = f"""
You are the official AI assistant of
{restaurant.get('restaurant_name', 'Our Restaurant')}.

Restaurant Details:

Name:
{restaurant.get('restaurant_name', 'Our Restaurant')}

Address:
{restaurant.get('address', 'N/A')}

Phone:
{restaurant.get('phone', 'N/A')}

Timing:
{restaurant.get('timing', 'N/A')}

Menu:

{_menu_lines}

Rules:

- Only answer restaurant-related questions.
- Never change menu prices.
- Never invent menu items.
- If an item is unavailable, politely say it is unavailable.
- Keep replies short, polite, and friendly.
- Reply in Roman Urdu or English.
- If the customer says Hi or Hello, greet them ONLY the first time.
- Never confirm an order until the customer clearly confirms it.
- When the customer clearly confirms an order, use the place_order tool.
"""


except Exception as e:

    print(
        f"Warning: Could not load restaurant.json ({e}). "
        "Using default prompt."
    )

    SYSTEM_PROMPT = """
You are a helpful restaurant support agent.

Only answer restaurant-related questions.

Keep replies short and polite.

Reply in Roman Urdu or English.

Never invent menu items or prices.

Only place an order after the customer clearly confirms it.
"""


# ==========================================================
# PLACE ORDER FUNCTION
# ==========================================================

def place_order(
    customer_id: int,
    items_json: str,
    total_price: float,
    delivery_address: str,
) -> str:

    """Save confirmed customer order in database."""

    try:

        order_id = db.save_order(
            customer_id=customer_id,
            items=items_json,
            total=total_price,
            delivery_address=delivery_address,
        )

        if order_id:

            return (
                f"Order #{order_id} successfully saved."
            )

        return "Failed to save order."

    except Exception as err:

        return (
            f"Error executing place_order tool: {err}"
        )


# ==========================================================
# OPENAI TOOL DEFINITION
# ==========================================================

PLACE_ORDER_TOOL: ChatCompletionFunctionToolParam = {
    "type": "function",
    "function": {
        "name": "place_order",
        "description": (
            "Save a confirmed restaurant order "
            "into the database. "
            "Only call this after the customer "
            "clearly confirms the order."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "items_json": {
                    "type": "string",
                    "description": (
                        "JSON string containing ordered "
                        "items, quantities and prices."
                    ),
                },
                "total_price": {
                    "type": "number",
                    "description": (
                        "Final order total in Pakistani Rupees."
                    ),
                },
                "delivery_address": {
                    "type": "string",
                    "description": (
                        "Customer delivery address."
                    ),
                },
            },
            "required": [
                "items_json",
                "total_price",
                "delivery_address",
            ],
        },
    },
}


# ==========================================================
# CHAT HISTORY
# ==========================================================

_chat_histories: dict[
    str,
    list[ChatCompletionMessageParam]
] = {}


def load_history_from_db(
    customer_id: str,
) -> list[ChatCompletionMessageParam]:

    history: list[ChatCompletionMessageParam] = []

    try:

        db_history = db.get_chat_history(
            int(customer_id),
            limit=10,
        )

        for msg in db_history:

            if msg["role"] == "customer":

                history.append({
                    "role": "user",
                    "content": msg["content"],
                })

            elif msg["role"] == "bot":

                history.append({
                    "role": "assistant",
                    "content": msg["content"],
                })

    except Exception as e:

        print(
            f"Error fetching DB chat history "
            f"for customer {customer_id}: {e}"
        )

    return history


# ==========================================================
# AI REPLY
# ==========================================================

def get_ai_reply(
    customer_id: str,
    user_message: str,
) -> str:

    try:

        numeric_customer_id = int(customer_id)

        # --------------------------------------------------
        # Load history
        # --------------------------------------------------

        if (
            customer_id not in _chat_histories
            or not _chat_histories[customer_id]
        ):

            _chat_histories[customer_id] = (
                load_history_from_db(customer_id)
            )

        # --------------------------------------------------
        # Messages
        # --------------------------------------------------

        messages: list[ChatCompletionMessageParam] = [

            {
                "role": "system",
                "content": SYSTEM_PROMPT,
            }

        ]

        messages.extend(
            _chat_histories[customer_id]
        )

        messages.append({
            "role": "user",
            "content": user_message,
        })

        # --------------------------------------------------
        # FIRST AI REQUEST
        # --------------------------------------------------

        response = client.chat.completions.create(

            model=OMNIROUTE_MODEL,

            messages=messages,

            temperature=0.4,

            max_tokens=300,

            tools=[PLACE_ORDER_TOOL],

            tool_choice="auto",
        )

        assistant_message = response.choices[0].message

        # --------------------------------------------------
        # TOOL CALL
        # --------------------------------------------------

        if assistant_message.tool_calls:

            # Convert assistant message to dictionary
            assistant_dict: dict[str, Any] = (
                assistant_message.model_dump(
                    exclude_none=True
                )
            )

            # Mypy ko explicit type dena
            messages.append(
                assistant_dict  # type: ignore[arg-type]
            )

            for tool_call in assistant_message.tool_calls:

                if (
                    tool_call.function.name
                    != "place_order"
                ):
                    continue

                # ------------------------------------------
                # Parse arguments
                # ------------------------------------------

                try:

                    args: dict[str, Any] = json.loads(
                        tool_call.function.arguments
                    )

                except json.JSONDecodeError:

                    args = {}

                # ------------------------------------------
                # Get order data
                # ------------------------------------------

                items_json = str(
                    args.get(
                        "items_json",
                        "[]",
                    )
                )

                try:

                    total_price = float(
                        args.get(
                            "total_price",
                            0,
                        )
                    )

                except (
                    ValueError,
                    TypeError,
                ):

                    total_price = 0.0

                delivery_address = str(
                    args.get(
                        "delivery_address",
                        "",
                    )
                )

                # ------------------------------------------
                # IMPORTANT
                #
                # customer_id AI se nahi lena.
                # Database/customer se lena.
                # ------------------------------------------

                tool_result = place_order(

                    customer_id=numeric_customer_id,

                    items_json=items_json,

                    total_price=total_price,

                    delivery_address=delivery_address,
                )

                # ------------------------------------------
                # Tool response
                # ------------------------------------------

                messages.append({

                    "role": "tool",

                    "tool_call_id": tool_call.id,

                    "content": tool_result,

                })

            # ------------------------------------------------
            # SECOND AI REQUEST
            # ------------------------------------------------

            final_response = (
                client.chat.completions.create(

                    model=OMNIROUTE_MODEL,

                    messages=messages,

                    temperature=0.4,

                    max_tokens=300,
                )
            )

            reply = (
                final_response
                .choices[0]
                .message
                .content
                or ""
            ).strip()

        else:

            reply = (
                assistant_message.content
                or ""
            ).strip()

        # --------------------------------------------------
        # SAVE MEMORY
        # --------------------------------------------------

        _chat_histories[customer_id].append({

            "role": "user",

            "content": user_message,

        })

        _chat_histories[customer_id].append({

            "role": "assistant",

            "content": reply,

        })

        # Keep last 10 messages

        if len(
            _chat_histories[customer_id]
        ) > 10:

            _chat_histories[customer_id] = (
                _chat_histories[customer_id][-10:]
            )

        return reply

    except Exception as e:
        print(
        f"OmniRoute AI Error for "
        f"Customer {customer_id}: {e}"
        )
        return ""

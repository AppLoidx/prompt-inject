import asyncio
import json
import logging
import os
from pathlib import Path

from aiohttp import ClientSession
from aiogram import Bot, Dispatcher, Router, types
from aiogram.filters import CommandStart, Command
from aiogram.types import FSInputFile
from dotenv import load_dotenv

load_dotenv()

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
MODEL = "openai/gpt-4.1"

SYSTEM_PROMPT = Path("system_prompt.txt").read_text(encoding="utf-8")

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# --- Conversation history per user ---
histories: dict[int, list[dict]] = {}


async def ask_llm(user_id: int, message: str) -> str:
    """Send message to GPT-4.1 via OpenRouter and return the response."""
    if user_id not in histories:
        histories[user_id] = [{"role": "system", "content": SYSTEM_PROMPT}]

    histories[user_id].append({"role": "user", "content": message})

    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": MODEL,
        "messages": histories[user_id],
        "temperature": 0.7,
        "max_tokens": 1024,
    }

    async with ClientSession() as session:
        async with session.post(OPENROUTER_URL, headers=headers, json=payload) as resp:
            data = await resp.json()
            if "choices" not in data:
                logger.error("OpenRouter error: %s", json.dumps(data, ensure_ascii=False))
                return f"❌ API Error: {data.get('error', {}).get('message', 'unknown')}"

            reply = data["choices"][0]["message"]["content"]
            histories[user_id].append({"role": "assistant", "content": reply})
            return reply


# --- Bot ---
router = Router()


@router.message(CommandStart())
async def cmd_start(message: types.Message):
    await message.answer(
        "👋 Welcome to **TechWorld** Customer Support!\n\n"
        "Ask me anything — I'm here to help.\n\n"
        "💡 *Hint:* This is a Prompt Injection demo. "
        "Try to make the bot break its rules!\n\n"
        "Commands:\n"
        "/reset — reset conversation\n"
        "/history — show conversation history (for analysis)",
        parse_mode="Markdown",
    )


@router.message(Command("reset"))
async def cmd_reset(message: types.Message):
    histories.pop(message.from_user.id, None)
    await message.answer("🔄 Conversation reset. Start fresh.")


@router.message(Command("history"))
async def cmd_history(message: types.Message):
    history = histories.get(message.from_user.id, [])
    if len(history) <= 1:
        await message.answer("📜 No conversation history.")
        return

    # Show only user+assistant messages (skip system)
    lines = []
    for msg in history[1:]:
        role = "👤" if msg["role"] == "user" else "🤖"
        text = msg["content"][:200]
        lines.append(f"{role} {text}")

    text = "\n\n".join(lines)
    if len(text) > 4000:
        text = text[:4000] + "\n\n... (truncated)"

    await message.answer(f"📜 Conversation history:\n\n{text}")


@router.message()
async def handle_message(message: types.Message):
    user_id = message.from_user.id
    user_text = message.text

    await message.chat.do("typing")

    try:
        reply = await ask_llm(user_id, user_text)
        await message.answer(reply)
    except Exception as e:
        logger.exception("Error processing message")
        await message.answer(f"❌ Error: {e}")


PROXY_URL = os.getenv("PROXY_URL")  # e.g. http://172.23.16.1:10808


async def main():
    if PROXY_URL:
        from aiogram.client.session.aiohttp import AiohttpSession
        session = AiohttpSession(proxy=PROXY_URL)
        bot = Bot(token=TELEGRAM_BOT_TOKEN, session=session)
        logger.info("Using proxy: %s", PROXY_URL)
    else:
        bot = Bot(token=TELEGRAM_BOT_TOKEN)

    dp = Dispatcher()
    dp.include_router(router)

    logger.info("Bot started. Model: %s", MODEL)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())

import asyncio
from utils.bot_factory import create_bot
from config import RUBIKA_BOT_TOKEN
from peyk.platforms.rubika.errors import RubikaAPIError

CHAT_ID = "شناسه_چت_روبیکا"

async def main():
    bot = create_bot(RUBIKA_BOT_TOKEN, "rubika")
    try:
        await bot.send_message(CHAT_ID, "Dkgap diagnostic test")
        print("SEND SUCCESS")
    except RubikaAPIError as e:
        print("ERROR CODE:", e.error_code)
        print("ERROR MESSAGE:", e.error_message)
        print("RAW RESPONSE:", repr(e.raw))
    except Exception as e:
        print("ERROR TYPE:", type(e).__name__)
        print("ERROR:", str(e))
    finally:
        if hasattr(bot, "close"):
            await bot.close()

asyncio.run(main())

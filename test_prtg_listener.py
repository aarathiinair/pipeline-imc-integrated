import asyncio
import aio_pika
from app.config import settings

RABBITMQ_URL = settings.RABBITMQ_URL
TEST_QUEUE = "test_prtg_output_queue"


async def listen():

    print("🟢 Starting TEST listener (no Jira will be created)\n")

    connection = await aio_pika.connect_robust(RABBITMQ_URL)

    async with connection:
        channel = await connection.channel()

        queue = await channel.declare_queue(TEST_QUEUE, durable=True)

        print(f"Listening on: {TEST_QUEUE}\n")

        async with queue.iterator() as q:
            async for message in q:
                async with message.process():
                    print("\n📦 FINAL JSON RECEIVED:")
                    print(message.body.decode())
                    print("\n--------------------------------\n")


if __name__ == "__main__":
    asyncio.run(listen())

import asyncio
import json
import logging
import aio_pika

from app.config import settings
from app.core.prtg_categorization_consumer.categorization_consumer import process_message
from app.core.prtg_categorization_consumer.email_model import OutlookEmail

RABBITMQ_URL = settings.RABBITMQ_URL
INPUT_QUEUE = "prtg.categorization"      # from scheduler
JIRA_QUEUE = settings.JIRA_QUEUE_NAME        # to notification/jira module
# JIRA_QUEUE = "test_prtg_output_queue"

# ===== TEST CONTROL =====
MAX_TEST_MESSAGES = 5
message_counter = 0
# ========================

async def start_consumer():

    print("🚀 PRTG Categorization Consumer Started")

    connection = await aio_pika.connect_robust(RABBITMQ_URL)

    async with connection:
        channel = await connection.channel()

        queue = await channel.declare_queue(INPUT_QUEUE, durable=True)

        print(f"Listening on queue: {INPUT_QUEUE}")

        async with queue.iterator() as queue_iter:
            async for message in queue_iter:

                global message_counter

                # STOP after test limit
                if message_counter >= MAX_TEST_MESSAGES:
                    print("\n🛑 TEST LIMIT REACHED. STOPPING CONSUMER.")
                    break

                async with message.process(requeue=False):

                    try:
                        data = json.loads(message.body.decode())

                        email = OutlookEmail(
                            subject=data.get("subject", ""),
                            body=data.get("content", ""),
                            message_id=data.get("email_id", "")
                        )

                        print(f"\n📩 Processing message #{message_counter+1}")

                        result = process_message(email)

                        print("\n========= RESULT =========")
                        print(result)
                        print("==========================\n")

                        # send only if ticket required
                        if result.get("action") == "CREATE_TICKET":

                            payload = result.get("payload")
                            payload["email_id"] = email.message_id

                            await channel.default_exchange.publish(
                                aio_pika.Message(
                                    body=json.dumps(payload).encode(),
                                    delivery_mode=aio_pika.DeliveryMode.PERSISTENT
                                ),
                                routing_key=JIRA_QUEUE
                            )

                            print("✅ Sent to TEST notification queue")
                            print("DEBUG SENT:", payload)

                        else:
                            print("ℹ️ No action required")

                        message_counter += 1

                    except Exception as e:
                        logging.exception("PRTG consumer error")


        # async with queue.iterator() as queue_iter:
        #     async for message in queue_iter:

        #         # AUTO ACK BLOCK
        #         async with message.process(requeue=False):

        #             try:
        #                 data = json.loads(message.body.decode())

        #                 email = OutlookEmail(
        #                     subject=data.get("subject", ""),
        #                     body=data.get("content", ""),
        #                     message_id=data.get("email_id", "")
        #                 )

        #                 result = process_message(email)

        #                 print("\n========= RESULT =========")
        #                 print(result)
        #                 print("==========================\n")

        #                 # Only send when ticket needed
        #                 if result.get("action") == "CREATE_TICKET":

        #                     payload = result

        #                     await channel.default_exchange.publish(
        #                         aio_pika.Message(
        #                             body=json.dumps(payload).encode(),
        #                             delivery_mode=aio_pika.DeliveryMode.PERSISTENT
        #                         ),
        #                         routing_key=JIRA_QUEUE
        #                     )

        #                     print("✅ Sent to Jira/notification queue")

        #                 else:
        #                     print("ℹ️ No action required")

        #             except Exception as e:
        #                 logging.exception("PRTG consumer error")


if __name__ == "__main__":
    asyncio.run(start_consumer())

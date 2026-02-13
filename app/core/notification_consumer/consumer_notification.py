import asyncio
import logging
import json
import aio_pika
import sqlite3
from datetime import datetime
from typing import Dict
from app.core.model_consumer.model_processing import ModelProcessing
#from app.config import settings
from app.core.model_consumer.model import load_model 
from app.core.notification_consumer.teams_integration import TeamsIntegration,EmailData, TriggerMatcher
# Setup basic logging
from app.core.model_consumer.mentenance_check import MaintenanceWindowService
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
from app.core.notification_consumer.jira_integration import JiraIntegration
from app.config import settings
from app.core.model_consumer.producer import send_data_to_queue
from app.db_functions.db_functions import *
from app.db_functions.db_schema2 import *
from app.logging.logging_config import notification_logger
from app.logging.logging_decorator import log_function_call
from app.core.notification_consumer.source_handler import SourceHandler

logger = logging.getLogger(__name__)

#from app.api.v1.endpoints.api import app_executor
# Global RabbitMQ URL reference (defined in main but needed here for publishing retry)
# We must define a placeholder here, it will be populated by main in a real application
RABBITMQ_URL_GLOBAL ="amqp://guest:guest@localhost/" #settings.RABBITMQ_URL

RABBITMQ_URL = settings.RABBITMQ_URL
JIRA_QUEUE_NAME = settings.JIRA_QUEUE_NAME
JIRA_DLQ_NAME = settings.JIRA_DLQ_NAME

# ==============================
# Dedicated Publish Function for Retry (Indentation Fixed)
# ==============================
@log_function_call(notification_logger)
async def publish_retry_message(
    body: bytes, routing_key: str, headers: Dict, url: str = RABBITMQ_URL_GLOBAL
):
    """Establishes an isolated connection/channel to republish the message."""
    try:
        connection = await aio_pika.connect_robust(url)
        async with connection:
            channel = await connection.channel()

            # --- FIX: Instantiate the Default Exchange object directly (name="") ---
            # This avoids the network conflict caused by trying to DECLARE the built-in exchange.
            default_exchange = aio_pika.Exchange(
                channel=channel,
                name="",
                type=aio_pika.ExchangeType.DIRECT,
                durable=True
            )
            # --- END FIX ---

            message_to_send = aio_pika.Message(
                body=body,
                headers=headers,
                delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            )

            await default_exchange.publish(
                message_to_send,
                routing_key=routing_key,
            )
            print(f"Successfully republished message for retry to '{routing_key}'")

    except Exception as e:
        logging.error(f"FATAL: Failed to republish message for retry: {e}")
        # If publishing fails here, the message is permanently lost, hence the importance of robust publish


# ==============================
# Consumer with DLQ (Indentation Fixed)
# ==============================
MAX_RETRIES = 5

@log_function_call(notification_logger)
async def process_message(message: aio_pika.IncomingMessage, dlx_exchange: aio_pika.Exchange,model,tokenizer,app_executor):
    # This context manager manages the lifecycle of the message on the consumption channel

    try:
        loop = asyncio.get_running_loop()
        body = json.loads(message.body.decode())
        # mp = ModelProcessing(model,tokenizer)
        # summary= await loop.run_in_executor(app_executor, mp.summary,body)
        output=body
        # await message.ack()
        #summary="test summary"
        # output["body"]=body["content"]
        # output["subject"]=body["subject"]
        # output['sender'] = body["sender_address"]
        # output['timestamp'] = body['received_time']
        # output['generated_summary']=body['summary']
        # output["path"]=body["msg_path"]
        
        # =====================================================================
        # NEW: Use SourceHandler for source-agnostic processing
        # =====================================================================
        source_handler = SourceHandler()
        sender_email = output.get('sender', '').strip()
        
        logger.info(f"\n{'='*70}")
        logger.info(f"📧 Processing message from sender: {sender_email}")
        
        # Call new SourceHandler.process() which handles everything
        handler_result = await source_handler.process(output, sender_email)
        
        logger.info(f"\n📋 Processing Result:")
        logger.info(f"   Source: {handler_result.get('source_name')}")
        logger.info(f"   Jira: {handler_result['jira_result'].get('ticket_key') if handler_result['jira_result'] else 'Skipped/Failed'}")
        logger.info(f"   Teams: {handler_result['teams_result'].get('channel') if handler_result['teams_result'] and handler_result['teams_result'].get('success') else 'Skipped/Failed'}")
        
        # =====================================================================
        # NEW: Update JiraEntry if Jira ticket was created
        # =====================================================================
        if handler_result['jira_result'] and handler_result['jira_result'].get('success'):
            jira_res = handler_result['jira_result']
            ticket_key = jira_res.get('ticket_key')
            assignee = jira_res.get('assignee', 'Unknown')
            
            db = next(get_db())
            try:
                # Check if JiraEntry already exists
                existing = db.query(JiraEntry).filter(JiraEntry.email_id == output.get('email_id')).first()
                
                if not existing:
                    data = {
                        'jiraticket_id': ticket_key,
                        'assigned_to': assignee,
                        'created_at': datetime.strptime(datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[0:23], '%Y-%m-%d %H:%M:%S.%f'),
                        'teams_flag': 'false'
                    }
                    row = insert_jira_entry(db, output.get('email_id'), data)
                    logger.info(f"   ✅ Created JiraEntry for {ticket_key}")
                else:
                    logger.info(f"   ℹ️ JiraEntry already exists for this email")
            except Exception as e:
                logger.error(f"   ❌ Failed to create JiraEntry: {e}")
            finally:
                db.close()
        
        # =====================================================================
        # NEW: Update JiraEntry if Teams notification was sent
        # =====================================================================
        if handler_result['teams_result'] and handler_result['teams_result'].get('success'):
            teams_res = handler_result['teams_result']
            channel = teams_res.get('channel')
            
            db = next(get_db())
            try:
                # Find the JiraEntry for this email and update teams_flag
                jira_entry = db.query(JiraEntry).filter(JiraEntry.email_id == output.get('email_id')).first()
                
                if jira_entry:
                    jira_entry.teams_flag = 'true'
                    jira_entry.teams_channel = channel
                    db.commit()
                    logger.info(f"   ✅ Updated JiraEntry with Teams notification status")
                else:
                    logger.info(f"   ℹ️ No JiraEntry found to update with Teams status")
            except Exception as e:
                logger.error(f"   ❌ Failed to update JiraEntry: {e}")
            finally:
                db.close()
        
        logger.info(f"{'='*70}\n")
    
        await message.ack()
        print("message acked")
                

        
        
        #logging.info("Received: %s", body)
        
            
        # Pipeline
        #parsed = await parse_message(body)
        #rules_output = await rules_engine(parsed)
        #await jira_function(rules_output)
        #print(f"done {rules_output}")

    except Exception as e:
        # Retry tracking in headers
        headers = message.headers or {}
        retries = headers.get("x-retries", 0)
        print(e)
        if retries < MAX_RETRIES:
            # Log the retry count being attempted
            logging.warning("Retry %s/%s for message %s", retries + 1, MAX_RETRIES, body)
            print(f"retrying and setting header to {retries + 1} time")

            # 1. NACK the current message delivery (DO NOT requeue)
            # This clears the message from the current consumption channel.
            await message.nack(requeue=False)

            # 2. Prepare NEW headers by copying existing ones
            new_headers = message.headers.copy() if message.headers else {}
            new_headers["x-retries"] = retries + 1

            # --- FIX: Delegate publishing to an isolated function/channel ---
            # This prevents the race condition and "channel closed" errors.
            await publish_retry_message(
                message.body,
                message.routing_key,
                new_headers
            )

        else:
            logging.error("Max retries reached. Sending to DLQ & DB...")
            await message.nack(requeue=False)

            # Send to DLQ using the dedicated DLX
            await dlx_exchange.publish(
                aio_pika.Message(
                    body=message.body,
                    headers={"x-error": str(e)},
                    delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                ),
                routing_key="dlq.jira",
            )
            print(f"DLQ done.")
            # Log to DB (uncommented for full functionality)
            #log_error_to_db(message.body.decode(), str(e))
        


# ==============================
# Main loop (Indentation Fixed)
# ==============================
@log_function_call(notification_logger)
async def consumer_main(app_executor,model,tokenizer):
    global RABBITMQ_URL_GLOBAL # Use global for the URL so the isolated function can access it

    # Setup logging again (redundant but ensures configuration)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    #init_db()

    #RABBITMQ_URL = "amqp://guest:guest@localhost/"
    # RABBITMQ_URL_GLOBAL = "amqp://guest:guest@localhost/" #settings.RABBITMQ_URL # Set the global variable for isolated publishing
    # QUEUE_NAME = "my_async_queue"#settings.QUEUE_NAME
    DLQ_NAME = "my_async_queue_dlq"
    #global pipe 
    # model,tokenizer = await asyncio.to_thread(load_model)
    connection = await aio_pika.connect_robust(RABBITMQ_URL,heartbeat=600 ,timeout=6000)
    async with connection:
        channel = await connection.channel()
        await channel.set_qos(prefetch_count=1)
        # Declare normal queue
        queue = await channel.declare_queue(JIRA_QUEUE_NAME, durable=True)

        # Declare Dead Letter Queue & Exchange
        dlx_exchange = await channel.declare_exchange("dlx", aio_pika.ExchangeType.DIRECT, durable=True)
        dlq = await channel.declare_queue(JIRA_DLQ_NAME, durable=True)
        await dlq.bind(dlx_exchange, routing_key="dlq.jira")

        logging.info("Consumer started. Waiting for messages in '%s'...", JIRA_QUEUE_NAME)
        print(f"starting")
        # Consume messages
        await queue.consume(lambda msg: process_message(msg, dlx_exchange,model,tokenizer,app_executor), no_ack=False)

        # Keep running
        await asyncio.Future()
    

# Check if the script is run directly
# if __name__ == "__main__":
#     try:
#         asyncio.run(consumer_main())
#     except KeyboardInterrupt:
#         logging.info("Consumer stopped by user.")

# for standalone testing
if __name__ == "__main__":
    import asyncio
    from concurrent.futures import ThreadPoolExecutor
    from app.core.model_consumer.model import load_model

    print("🚀 Notification Consumer Started (Jira + Teams)")

    executor = ThreadPoolExecutor(max_workers=2)

    # load model same like API
    model, tokenizer = asyncio.run(asyncio.to_thread(load_model))

    asyncio.run(consumer_main(executor, model, tokenizer))
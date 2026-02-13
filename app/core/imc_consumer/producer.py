"""
IMC Producer - Sends messages to Jira notification queue
"""
import asyncio
import logging
import json
from typing import Dict
import aio_pika
from app.config import settings
from app.logging.logging_config import model_logger
from app.logging.logging_decorator import log_function_call

JIRA_QUEUE_NAME = settings.JIRA_QUEUE_NAME


@log_function_call(model_logger)
async def send_to_jira_queue(channel: aio_pika.abc.AbstractChannel, message_data: Dict):
    """
    Send message to Jira notification queue
    
    Args:
        channel: Active RabbitMQ channel
        message_data: Dict containing incident details for Jira ticket creation
    """
    try:
        body_bytes = json.dumps(message_data).encode("utf-8")
        message = aio_pika.Message(
            body=body_bytes,
            content_type="application/json",
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT
        )
        
        await channel.default_exchange.publish(message, routing_key=JIRA_QUEUE_NAME)
        logging.info(f"[IMC PRODUCER] Sent message to Jira queue: incident_id={message_data.get('incident_id')}")
        
    except Exception as e:
        logging.error(f"[IMC PRODUCER] Failed to send to Jira queue: {e}")
        raise
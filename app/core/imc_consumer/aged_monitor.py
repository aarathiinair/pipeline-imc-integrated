"""
Aged Incident Monitor - Runs every minute to check for incidents that need tickets
Sends Jira tickets for incidents open > 5 minutes without tickets
"""
import asyncio
import logging
from datetime import datetime
import aio_pika
from app.config import settings
from app.db_functions.db_schema2 import get_db
from app.db_functions.imc_db_functions import (
    get_aged_incidents,
    update_incident_jira_ticket_sent, get_down_email_for_jira
)
from app.core.imc_consumer.producer import send_to_jira_queue
from app.logging.logging_config import model_logger
from app.logging.logging_decorator import log_function_call

RABBITMQ_URL = settings.RABBITMQ_URL
AGED_THRESHOLD_MINUTES = 5



@log_function_call(model_logger)
async def check_aged_incidents(channel: aio_pika.Channel):
    """
    Check for aged incidents and send Jira tickets
    Uses FOR UPDATE SKIP LOCKED to prevent race conditions
    """
    db = next(get_db())
    
    try:
        aged_incidents = get_aged_incidents(db, AGED_THRESHOLD_MINUTES)
        
        for incident in aged_incidents:
            incident_id = incident['id']
            device_id = incident['device_id']
            created_at = incident['created_at']
            
            # Get email metadata from RawEmail table via ProcessedEmails
            email_metadata = get_down_email_for_jira(db, incident_id)
            
            if not email_metadata:
                logging.warning(f"[AGED MONITOR] No email found for incident {incident_id}")
                continue
            
            # Calculate aged duration
            aged_duration = (datetime.now() - created_at).total_seconds() / 60
            
            # Send aged Jira ticket
            jira_message = {
                'incident_id': incident_id,
                'device_id': device_id,
                'event_type': 'down',
                'timestamp': created_at.isoformat(),
                'email_content': {
                    'subject': email_metadata['subject'],
                    'body': email_metadata['body'],
                    'from': email_metadata['from_email'],
                    'received_at': email_metadata['received_at'].isoformat()
                },
                'metadata': {
                    'aged_duration_minutes': int(aged_duration)
                }
            }
            
            await send_to_jira_queue(channel, jira_message)
            
            # Mark ticket as sent
            update_incident_jira_ticket_sent(db, incident_id, True)
            
            logging.info(f"[AGED MONITOR] Sent aged ticket for incident {incident_id} ({aged_duration:.1f} min old)")
        
        db.commit()
        
    except Exception as e:
        logging.error(f"[AGED MONITOR] Error checking aged incidents: {e}")
        db.rollback()
    finally:
        db.close()


@log_function_call(model_logger)
async def aged_monitor_loop():
    """
    Main aged monitor loop - runs every minute
    """
    logging.info("[AGED MONITOR] Starting aged incident monitor...")
    
    connection = await aio_pika.connect_robust(RABBITMQ_URL, heartbeat=600, timeout=6000)
    
    async with connection:
        channel = await connection.channel()
        
        while True:
            try:
                await check_aged_incidents(channel)
                await asyncio.sleep(60)  # Check every minute
            except Exception as e:
                logging.error(f"[AGED MONITOR] Loop error: {e}")
                await asyncio.sleep(60)
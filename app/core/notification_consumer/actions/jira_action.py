"""
Jira Action - Wrapper for JiraIntegration with source-aware processing.

Handles Jira ticket creation for different monitoring sources.
Maintains backward compatibility with existing JiraIntegration logic.
"""
import logging
import asyncio
from typing import Dict, Any, Optional, Tuple
from app.db_functions.db_schema2 import MonitoringSource
from app.core.notification_consumer.jira_integration import JiraIntegration
from app.logging.logging_config import notification_logger
from app.logging.logging_decorator import log_function_call

logger = logging.getLogger(__name__)


class JiraAction:
    """
    Executes Jira ticket creation for a specific monitoring source.
    
    Wraps the existing JiraIntegration class and adds:
    - Source-specific logging
    - Result formatting
    - Error handling
    """
    
    def __init__(self, source_config: MonitoringSource):
        """
        Initialize Jira action handler.
        
        Args:
            source_config: MonitoringSource configuration
        """
        self.source_config = source_config
        self.jira = JiraIntegration()
        logger.info(f"   📌 JiraAction initialized for source: {source_config.source_name}")
    
    @log_function_call(notification_logger)
    async def execute(self, email_data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        Execute Jira ticket creation.
        
        Args:
            email_data: Email data with trigger_name, priority, resource_name, etc.
            
        Returns:
            Dictionary with ticket details:
            {
                'ticket_key': str,
                'machine_name': str,
                'category': str,
                'assignee': str,
                'source': str,
                'source_id': int
            }
            Returns None on failure.
        """
        try:
            logger.info(f"   ⏳ Creating Jira ticket for {self.source_config.source_name}...")
            # new changes
            source = (self.source_config.source_name or "").lower()

            # ==========================================================
            # 🔒 CONTROLUP FLOW (UNCHANGED)
            # ==========================================================
            if source == "controlup":
                logger.info("Using CONTROLUP Jira logic")
            
                # Extract assignee email from the email data or use responsible person
                assignee_email = email_data.get('assigned_to') or email_data.get('responsible_person') or 'simon.schmid@bitzer.de'
            
                # Call existing JiraIntegration.create_ticket_sync()
                # This runs in thread executor to avoid blocking
                loop = asyncio.get_event_loop()
                result = await loop.run_in_executor(
                    None,
                    self.jira.create_ticket_sync,
                    email_data,
                    assignee_email
                )
            
                if result:
                    ticket_key, machine_name, category, assignee_name = result
                    
                    logger.info(f"   ✅ Jira ticket created: {ticket_key}")
                    logger.info(f"      Machine: {machine_name}")
                    logger.info(f"      Category: {category}")
                    logger.info(f"      Assignee: {assignee_name}")
                    
                    return {
                        'ticket_key': ticket_key,
                        'machine_name': machine_name,
                        'category': category,
                        'assignee': assignee_name,
                        'source': self.source_config.source_name,
                        'source_id': self.source_config.source_id,
                        'success': True
                    }
                else:
                    logger.error(f"   ❌ Jira ticket creation returned None")
                    return {
                        'success': False,
                        'error': 'create_ticket_sync returned None',
                        'source': self.source_config.source_name,
                        'source_id': self.source_config.source_id
                    }
            
            # ==========================================================
            # 🌍 GENERIC FLOW FOR ALL OTHER SOURCES
            # ==========================================================
            logger.info("Using GENERIC Jira logic")

            jira_title = email_data.get("subject", "Monitoring Alert")
            jira_description = email_data.get("body", "No description provided")
            jira_priority = email_data.get("priority", "Medium")

            assigned_to = email_data.get("assigned_to")   # group or a person
            attachments = email_data.get("attachments", [])

            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(
                None,
                self.jira.create_generic_ticket,
                jira_title,
                jira_description,
                jira_priority,
                assigned_to,
                attachments
            )

            if result:
                ticket_key = result

                logger.info(f"   ✅ Jira ticket created: {ticket_key}")

                return {
                    'ticket_key': ticket_key,
                    'assignee': assigned_to,
                    'source': self.source_config.source_name,
                    'source_id': self.source_config.source_id,
                    'success': True
                }

            else:
                logger.error(f"   ❌ Jira ticket creation returned None")
                return {
                    'success': False,
                    'error': 'create_generic_ticket returned None',
                    'source': self.source_config.source_name,
                    'source_id': self.source_config.source_id
                }
            
                
        except Exception as e:
            logger.error(f"   ❌ Jira action failed: {e}", exc_info=True)
            return {
                'success': False,
                'error': str(e),
                'source': self.source_config.source_name,
                'source_id': self.source_config.source_id
            }

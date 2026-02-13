"""
Teams Action - Wrapper for TeamsIntegration with source-aware processing.

Handles Teams notifications for different monitoring sources.
Maintains backward compatibility with existing TeamsIntegration logic.
"""
import logging
import asyncio
from typing import Dict, Any, Optional
from app.db_functions.db_schema2 import MonitoringSource
from app.core.notification_consumer.teams_integration import TeamsIntegration, EmailData, TriggerMatcher
from app.logging.logging_config import notification_logger
from app.logging.logging_decorator import log_function_call

logger = logging.getLogger(__name__)


class TeamsAction:
    """
    Executes Teams notification for a specific monitoring source.
    
    Wraps the existing TeamsIntegration class and adds:
    - Source-specific logging
    - Result formatting
    - Error handling
    """
    
    def __init__(self, source_config: MonitoringSource):
        """
        Initialize Teams action handler.
        
        Args:
            source_config: MonitoringSource configuration
        """
        self.source_config = source_config
        self.teams = TeamsIntegration()
        logger.info(f"   💬 TeamsAction initialized for source: {source_config.source_name}")
    
    @log_function_call(notification_logger)
    async def execute(self, email_data: Dict[str, Any], 
                      jira_result: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        """
        Execute Teams notification.
        
        Args:
            email_data: Email data with subject, body, priority, trigger_name, etc.
            jira_result: Optional result from Jira action (for linking in Teams message)
            
        Returns:
            Dictionary with Teams send result:
            {
                'success': bool,
                'channel': str,
                'team': str,
                'confidence': float,
                'source': str,
                'source_id': int,
                'status_code': int (if success)
            }
            Returns dict with success=False on failure.
        """
        try:
            logger.info(f"   ⏳ Sending Teams notification for {self.source_config.source_name}...")
            
            # Convert email_data dict to EmailData object
            email_obj = EmailData.from_dict(email_data)
            
            # Extract JIRA ticket key if available
            jira_key = None
            machine_name = None
            category = None
            assignee = None
            
            if jira_result and jira_result.get('success'):
                jira_key = jira_result.get('ticket_key')
                machine_name = jira_result.get('machine_name')
                category = jira_result.get('category')
                assignee = jira_result.get('assignee')
                logger.info(f"      JIRA ticket: {jira_key}")
            
            # Call existing TeamsIntegration.send_notification()
            teams_result = await self.teams.send_notification(
                email_obj,
                jira_key=jira_key,
                machine_name=machine_name,
                category=category,
                assignee=assignee
            )
            
            if teams_result and teams_result.get('success'):
                logger.info(f"   ✅ Teams notification sent")
                logger.info(f"      Channel: {teams_result.get('channel')}")
                logger.info(f"      Team: {teams_result.get('team')}")
                logger.info(f"      Confidence: {teams_result.get('confidence', 0)*100:.0f}%")
                
                return {
                    'success': True,
                    'channel': teams_result.get('channel'),
                    'team': teams_result.get('team'),
                    'confidence': teams_result.get('confidence', 0),
                    'status_code': teams_result.get('status_code', 202),
                    'source': self.source_config.source_name,
                    'source_id': self.source_config.source_id
                }
            else:
                error_reason = teams_result.get('reason', 'Unknown error') if teams_result else 'No result'
                logger.warning(f"   ⚠️ Teams notification failed: {error_reason}")
                
                return {
                    'success': False,
                    'error': error_reason,
                    'team': teams_result.get('team') if teams_result else None,
                    'confidence': teams_result.get('confidence', 0) if teams_result else 0,
                    'source': self.source_config.source_name,
                    'source_id': self.source_config.source_id
                }
                
        except Exception as e:
            logger.error(f"   ❌ Teams action failed: {e}", exc_info=True)
            return {
                'success': False,
                'error': str(e),
                'source': self.source_config.source_name,
                'source_id': self.source_config.source_id
            }

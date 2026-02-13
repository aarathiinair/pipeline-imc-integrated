"""
Action Dispatcher for routing to Jira and Teams actions.

Routes based on source configuration and delegates execution.
"""
import logging
from typing import Dict, Any, Optional
from app.db_functions.db_schema2 import MonitoringSource
from app.logging.logging_config import notification_logger
from app.logging.logging_decorator import log_function_call

logger = logging.getLogger(__name__)


class ActionDispatcher:
    """
    Routes email processing actions to appropriate handlers.
    
    Handles:
    - Jira ticket creation
    - Teams notifications
    
    Based on source configuration flags.
    """
    
    def __init__(self):
        pass
    
    @log_function_call(notification_logger)
    async def execute_jira_action(self, email_data: Dict[str, Any], 
                                   source_config: MonitoringSource) -> Optional[Dict[str, Any]]:
        """
        Execute Jira ticket creation action.
        
        Args:
            email_data: Email content dictionary
            source_config: MonitoringSource configuration
            
        Returns:
            Dictionary with ticket details or None on failure
        """
        from app.core.notification_consumer.actions.jira_action import JiraAction
        
        jira_action = JiraAction(source_config)
        return await jira_action.execute(email_data)
    
    @log_function_call(notification_logger)
    async def execute_teams_action(self, email_data: Dict[str, Any], 
                                    source_config: MonitoringSource,
                                    jira_result: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        """
        Execute Teams notification action.
        
        Args:
            email_data: Email content dictionary
            source_config: MonitoringSource configuration
            jira_result: Optional result from Jira action (for linking)
            
        Returns:
            Dictionary with Teams send result or None on failure
        """
        from app.core.notification_consumer.actions.teams_action import TeamsAction
        
        teams_action = TeamsAction(source_config)
        return await teams_action.execute(email_data, jira_result)

"""
Source-Agnostic Handler for Email Processing

Orchestrates the flow of emails from different monitoring sources,
loading per-source configuration and delegating actions.
"""
import logging
from typing import Dict, Any, Optional, Tuple
from app.db_functions.db_schema2 import get_db, MonitoringSource, SourceActionLog
from app.logging.logging_config import notification_logger
from app.logging.logging_decorator import log_function_call
from datetime import datetime

logger = logging.getLogger(__name__)


class SourceHandler:
    """
    Orchestrates email processing based on source configuration.
    
    Workflow:
    1. Extract sender_email from incoming email
    2. Lookup source in MonitoringSource table
    3. Load config (create_jira, send_teams, etc.)
    4. Delegate to ActionDispatcher with config
    5. Log results to SourceActionLog
    """
    
    def __init__(self):
        self._source_cache: Dict[str, MonitoringSource] = {}
        self._cache_loaded = False
    
    @log_function_call(notification_logger)
    def _load_sources_from_db(self) -> Dict[str, MonitoringSource]:
        """Load all monitoring sources from database into cache."""
        try:
            db = next(get_db())
            sources = db.query(MonitoringSource).all()
            db.close()
            
            cache = {}
            for source in sources:
                cache[source.sender_email.lower()] = source
            
            self._source_cache = cache
            self._cache_loaded = True
            logger.info(f"✅ Loaded {len(cache)} monitoring sources from database")
            return cache
            
        except Exception as e:
            logger.error(f"❌ Failed to load monitoring sources: {e}")
            return {}
    
    @log_function_call(notification_logger)
    def get_source_config(self, sender_email: str) -> Optional[MonitoringSource]:
        """
        Get source configuration by sender email.
        Loads from cache if available, otherwise queries database.
        
        Args:
            sender_email: The email sender address
            
        Returns:
            MonitoringSource object or None if not found
        """
        if not sender_email:
            logger.warning("⚠️ No sender email provided")
            return None
        
        sender_email = sender_email.lower().strip()
        
        # Load cache if not already loaded
        if not self._cache_loaded:
            self._load_sources_from_db()
        
        # Check cache
        if sender_email in self._source_cache:
            source = self._source_cache[sender_email]
            logger.info(f"📋 Found source config: {source.source_name}")
            return source
        
        logger.warning(f"⚠️ No source config found for sender: {sender_email}")
        return None
    
    @log_function_call(notification_logger)
    async def process(self, email_data: Dict[str, Any], sender_email: str) -> Dict[str, Any]:
        """
        Main orchestration method.
        
        Args:
            email_data: Dictionary with email content (trigger_name, priority, body, etc.)
            sender_email: The sender's email address
            
        Returns:
            Dictionary with processing results:
            {
                'email_id': str,
                'source_name': str,
                'jira_result': Dict or None,
                'teams_result': Dict or None,
                'action_logs': List[Dict]
            }
        """
        # Step 1: Get source configuration
        source_config = self.get_source_config(sender_email)
        
        if not source_config:
            logger.error(f"❌ Unable to process email: unknown source '{sender_email}'")
            return {
                'email_id': email_data.get('email_id'),
                'source_name': 'Unknown',
                'jira_result': None,
                'teams_result': None,
                'action_logs': [],
                'error': f'Source not found: {sender_email}'
            }
        
        email_id = email_data.get('email_id')
        source_name = source_config.source_name
        action_logs = []
        
        logger.info(f"\n{'='*70}")
        logger.info(f"📧 Processing email from source: {source_name}")
        logger.info(f"   Email ID: {email_id}")
        # logger.info(f"   Trigger: {email_data.get('trigger_name', 'N/A')}")
        # logger.info(f"   Priority: {email_data.get('priority', 'N/A')}")
        logger.info("Payload received:")

        for key, value in email_data.items():

            # Skipping full body logging
            if key.lower() == "body":
                if value:
                    preview = str(value)[:120].replace("\n", " ")
                    logger.info(f"      body: [preview] {preview}...")
                else:
                    logger.info("      body: [empty]")
                continue

            # add attachments logging (count only)
            if key.lower() == "attachments":
                count = len(value) if isinstance(value, list) else 0
                logger.info(f"      attachments: {count} file(s)")
                continue

            # hide very large values
            if isinstance(value, str) and len(value) > 200:
                logger.info(f"      {key}: [long text hidden]")
                continue

            # normal logging
            logger.info(f"      {key}: {value}")
        
        # Step 2: Import ActionDispatcher here to avoid circular imports
        from app.core.notification_consumer.actions.action_dispatcher import ActionDispatcher
        dispatcher = ActionDispatcher()
        
        jira_result = None
        teams_result = None
        
        # Step 3: Dispatch Jira action if enabled
        if source_config.create_jira_enabled:
            logger.info(f"   ✅ Jira enabled for {source_name}")
            try:
                jira_result = await dispatcher.execute_jira_action(email_data, source_config)
                
                # Log success
                self._log_action(
                    email_id, source_config.source_id, 'JIRA_CREATED',
                    'SUCCESS' if jira_result and jira_result.get('ticket_key') else 'FAILED',
                    jira_result
                )
                action_logs.append({
                    'action': 'JIRA_CREATED',
                    'status': 'SUCCESS' if jira_result else 'FAILED',
                    'result': jira_result
                })
            except Exception as e:
                logger.error(f"   ❌ Jira action failed: {e}")
                self._log_action(email_id, source_config.source_id, 'JIRA_CREATED', 'FAILED', str(e))
                action_logs.append({'action': 'JIRA_CREATED', 'status': 'FAILED', 'error': str(e)})
        else:
            logger.info(f"   ⏭️  Jira disabled for {source_name}")
            self._log_action(email_id, source_config.source_id, 'JIRA_CREATED', 'SKIPPED', 'Disabled in config')
            action_logs.append({'action': 'JIRA_CREATED', 'status': 'SKIPPED', 'reason': 'Disabled'})
        
        # Step 4: Dispatch Teams action if enabled
        if source_config.send_teams_enabled:
            logger.info(f"   ✅ Teams enabled for {source_name}")
            try:
                teams_result = await dispatcher.execute_teams_action(
                    email_data, source_config, jira_result
                )
                
                # Log success
                self._log_action(
                    email_id, source_config.source_id, 'TEAMS_SENT',
                    'SUCCESS' if teams_result and teams_result.get('success') else 'FAILED',
                    teams_result
                )
                action_logs.append({
                    'action': 'TEAMS_SENT',
                    'status': 'SUCCESS' if teams_result and teams_result.get('success') else 'FAILED',
                    'result': teams_result
                })
            except Exception as e:
                logger.error(f"   ❌ Teams action failed: {e}")
                self._log_action(email_id, source_config.source_id, 'TEAMS_SENT', 'FAILED', str(e))
                action_logs.append({'action': 'TEAMS_SENT', 'status': 'FAILED', 'error': str(e)})
        else:
            logger.info(f"   ⏭️  Teams disabled for {source_name}")
            self._log_action(email_id, source_config.source_id, 'TEAMS_SENT', 'SKIPPED', 'Disabled in config')
            action_logs.append({'action': 'TEAMS_SENT', 'status': 'SKIPPED', 'reason': 'Disabled'})
        
        logger.info(f"{'='*70}\n")
        
        return {
            'email_id': email_id,
            'source_name': source_name,
            'source_id': source_config.source_id,
            'jira_result': jira_result,
            'teams_result': teams_result,
            'action_logs': action_logs
        }
    
    @log_function_call(notification_logger)
    def _log_action(self, email_id: str, source_id: int, action_type: str, 
                    status: str, details: Any) -> None:
        """
        Log action result to SourceActionLog table.
        
        Args:
            email_id: The email ID
            source_id: The source ID
            action_type: Type of action (e.g., JIRA_CREATED, TEAMS_SENT)
            status: Result status (SUCCESS, FAILED, SKIPPED)
            details: Details dict or string
        """
        try:
            db = next(get_db())
            
            # Convert details to JSON string if dict
            if isinstance(details, dict):
                import json
                details_str = json.dumps(details, default=str)
            else:
                details_str = str(details)
            
            log_entry = SourceActionLog(
                email_id=email_id,
                source_id=source_id,
                action_type=action_type,
                status=status,
                details=details_str,
                created_at=datetime.strptime(datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[0:23], '%Y-%m-%d %H:%M:%S.%f')
            )
            db.add(log_entry)
            db.commit()
            db.close()
            
            logger.debug(f"   📝 Logged action: {action_type} ({status})")
        except Exception as e:
            logger.error(f"   ❌ Failed to log action: {e}")

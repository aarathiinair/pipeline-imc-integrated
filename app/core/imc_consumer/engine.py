"""
IMC Business Rules Engine
Decides whether to create Jira ticket based on alert type and conditions
"""
from datetime import datetime, timedelta
from typing import Dict, Optional


def evaluate_business_rules(
    alert_category: str,
    alert_type: str,
    severity: str,
    usage: float,
    incident: Optional[Dict],
    email_timestamp: datetime
) -> str:
    """
    Evaluate business rules to determine action
    
    Args:
        alert_category: REACHABILITY, DISK, BACKUP, UNKNOWN
        alert_type: down/up/critical/info/unknown
        severity: Critical/Info
        usage: Disk usage percentage (for DISK alerts)
        incident: Existing incident dict or None
        email_timestamp: Timestamp of current email
    
    Returns:
        Action string: CREATE_P1, CREATE_P2, RESOLVE, WAIT, IGNORE
    """
    
    # ============================================
    # REACHABILITY (Device Down/Up)
    # ============================================
    if alert_category == "REACHABILITY":
        if alert_type == "down":
            # Check if ticket already exists
            if incident and incident.get('jira_ticket_sent'):
                return "WAIT"  # Duplicate suppression
            
            # Check for delayed email (instant P1 if email is old > 5 mins)
            try:
                time_since_email = (datetime.now() - email_timestamp).total_seconds() / 60
                if time_since_email >= 5.0:
                    return "CREATE_P1"
            except:
                pass
            
            # Standard case: wait for aged monitor (5 min threshold)
            return "WAIT"
        
        elif alert_type == "up":
            # UP emails resolve incidents
            # Zombie protection: if ticket exists, keep open for human verification
            if incident and incident.get('jira_ticket_sent'):
                return "WAIT"  # Don't auto-resolve if ticket was sent
            
            # No ticket exists, safe to resolve
            return "RESOLVE"
    
    # ============================================
    # DISK USAGE
    # ============================================
    elif alert_category == "DISK":
        if severity == "Critical" and usage >= 90.0:
            # Check if ticket already exists
            if incident and incident.get('jira_ticket_sent'):
                return "WAIT"  # Duplicate suppression
            return "CREATE_P2"
        else:
            # Disk usage below threshold or Info severity
            return "RESOLVE"
    
    # ============================================
    # BACKUP STATUS
    # ============================================
    elif alert_category == "BACKUP":
        if severity == "Critical":  # Failure or Part Succeeded
            # Check if ticket already exists
            if incident and incident.get('jira_ticket_sent'):
                return "WAIT"  # Duplicate suppression
            return "CREATE_P2"
        else:  # Success
            return "RESOLVE"
    
    # ============================================
    # UNKNOWN
    # ============================================
    elif alert_category == "UNKNOWN":
        return "IGNORE"
    
    return "IGNORE"


def should_create_jira_ticket(action: str) -> bool:
    """Check if action requires Jira ticket creation"""
    return action in ["CREATE_P1", "CREATE_P2"]


def get_priority_from_action(action: str) -> str:
    """Extract priority from action"""
    if action == "CREATE_P1":
        return "P1"
    elif action == "CREATE_P2":
        return "P2"
    return "Medium"
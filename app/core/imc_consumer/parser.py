"""
IMC Email Parser - Extracts structured data from IMC alert emails
Handles REACHABILITY (DOWN/UP), DISK, BACKUP, and UNKNOWN alert types
"""
import re
from datetime import datetime
from typing import Dict


def extract_imc_data(message: Dict) -> Dict:
    """
    Parse IMC email message and extract key fields
    
    Args:
        message: Dict with keys: email_id, subject, content, sender_address, timestamp
    
    Returns:
        Dict with: device_id, alert_category, type (down/up/critical/info), 
                   timestamp, severity, usage (for disk), raw_content
    """
    subject = message.get('subject', '')
    body = message.get('content', '')
    combined = (subject + ' ' + body)
    combined_lower = combined.lower()
    
    # 1. DEVICE IDENTIFICATION
    device_id = "UNKNOWN"
    
    # Pattern 1: "Alarm Notice: DEVICENAME(xxx)"
    match = re.search(r'(?:alarm|notice):\s+([A-Z0-9_-]+)\(', subject, re.IGNORECASE)
    if match:
        device_id = match.group(1).upper()
    
    # Pattern 2: Backup format "BITZER_DEVICENAME_Backup"
    if device_id == "UNKNOWN":
        backup_match = re.search(r'BITZER[_-]([A-Z0-9]+)[_-]?Backup', subject, re.IGNORECASE)
        if backup_match:
            device_id = f"BITZER_{backup_match.group(1).upper()}"
    
    # 2. ALERT CATEGORY CLASSIFICATION
    alert_category = "UNKNOWN"
    
    if "backup" in combined_lower:
     alert_category = "BACKUP"
    elif "disk" in combined_lower:
     alert_category = "DISK"
    elif any(k in combined_lower for k in ["reachability", "ping", "unreachable", "respond", "down", "up"]):
     alert_category = "REACHABILITY"
    
    # 3. SEVERITY EXTRACTION
    severity = "Info"
    if '[critical]' in combined_lower:
        severity = "Critical"
    elif '[info]' in combined_lower:
        severity = "Info"
    
    # 4. TYPE DETECTION (depends on alert category)
    alert_type = None
    
    if alert_category == "REACHABILITY":
        # UP/Recovery indicators
        if any(keyword in combined_lower for keyword in [
            'recovered', 'recovery', 'up', 'reachable', 'resolved', '[info]'
        ]):
            alert_type = "up"
        else:
            alert_type = "down"
    
    elif alert_category == "DISK":
        # For DISK, type is same as severity
        alert_type = "critical" if severity == "Critical" else "info"
    
    elif alert_category == "BACKUP":
        # CRITICAL FIX: "Part Succeeded" is actually a FAILURE
        if "part succeeded" in combined_lower:
            severity = "Critical"
            alert_type = "critical"
        elif any(keyword in combined_lower for keyword in ['succeeded', 'success']):
            severity = "Info"
            alert_type = "info"
        elif "fail" in combined_lower:
            severity = "Critical"
            alert_type = "critical"
        else:
            alert_type = "info"  # Default safe fallback
    
    else:  # UNKNOWN
        alert_type = "unknown"
    
    # 5. DISK USAGE EXTRACTION (for DISK alerts only)
    usage = 0.0
    if alert_category == "DISK":
        # Try pattern: "is '90.5%'" or "is 90.5%"
        u_match = re.search(r'is\s+["\']?([\d.]+)\s*%["\']?', combined, re.IGNORECASE)
        if u_match:
            usage = float(u_match.group(1))
        else:
            # Fallback: find all percentages and pick one that's not exactly 90.00
            all_pcts = re.findall(r'([\d.]+)\s*%', combined)
            for p in all_pcts:
                val = float(p)
                if val != 90.00:
                    usage = val
                    break
    
    # 6. TIMESTAMP EXTRACTION
    timestamp = None
    
    # Try "Trap Time" from body
    trap_match = re.search(
        r'Trap Time:\s*(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})',
        body, re.IGNORECASE
    )
    if trap_match:
        try:
            timestamp = datetime.strptime(trap_match.group(1), "%Y-%m-%d %H:%M:%S")
        except ValueError:
            pass
    
    # Try "Finished time" for backups
    if timestamp is None and alert_category == "BACKUP":
        fin_match = re.search(
            r'Finished time:\s*(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})',
            body, re.IGNORECASE
        )
        if fin_match:
            try:
                timestamp = datetime.strptime(fin_match.group(1), "%Y-%m-%d %H:%M:%S")
            except ValueError:
                pass
    
    # Fallback to message timestamp
    if timestamp is None:
        try:
            timestamp = datetime.fromisoformat(message['timestamp'])
        except:
            timestamp = datetime.now()
    
    return {
        'device_id': device_id,
        'alert_category': alert_category,  # REACHABILITY, DISK, BACKUP, UNKNOWN
        'type': alert_type,  # down/up (for REACHABILITY), critical/info (for DISK/BACKUP), unknown
        'timestamp': timestamp,
        'severity': severity,
        'usage': usage,  # Only for DISK alerts
        'raw_content': combined
    }


def validate_imc_email(parsed_data: Dict) -> bool:
    """
    Validate that parsed data is sufficient for processing
    
    Returns:
        True if valid, False if should be ignored
    """
    # Must have a device_id
    if not parsed_data.get('device_id') or parsed_data['device_id'] == "UNKNOWN":
        return False
    
    # Must have valid alert_category
    if not parsed_data.get('alert_category'):
        return False
    
    # UNKNOWN category should be ignored
    if parsed_data.get('alert_category') == 'UNKNOWN':
        return False
    
    return True
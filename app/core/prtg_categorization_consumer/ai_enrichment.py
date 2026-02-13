from transformers import AutoTokenizer, AutoModelForCausalLM
import torch
from app.config import settings

MODEL_NAME = settings.LLM_PATH # "Qwen/Qwen3-4B-Instruct"

# Load tokenizer
tokenizer = AutoTokenizer.from_pretrained(
    MODEL_NAME,
    trust_remote_code=True
)

# Load model (this is optimized according to CPU limitations)
model = AutoModelForCausalLM.from_pretrained(
    MODEL_NAME,
    torch_dtype=torch.float32,   # CPU-safe
    device_map="cpu",
    trust_remote_code=True
)

model.eval()


def generate_ai_description(parsed_body: dict) -> str:
    """
    Generates AI-based summary and recommended actions
    using optimized Qwen3-4B on CPU.
    """

    try:
        device = parsed_body.get("device", "Unknown device")
        sensor = parsed_body.get("sensor", "Unknown sensor")
        status = parsed_body.get("status", "Unknown status")
        last_message = parsed_body.get("last message", "")
        priority = parsed_body.get("priority", "Unknown")

        prompt = f"""
You are a senior System Operations Engineer.

Analyze the following PRTG monitoring alert and produce a clear, professional incident summary suitable for a Jira ticket.

Alert Details:
Device: {device}
Sensor: {sensor}
Status: {status}
Priority: {priority}
Last message: {last_message}

Instructions:
- Write a concise incident summary (max 3 lines)
- Provide 4-6 actionable troubleshooting steps
- Focus on network/SNMP/connectivity issues
- Do NOT output JSON
- Do NOT invent data
- Keep response professional and technical
- Output must be ready to paste into Jira ticket

Output format strictly:

Incident Summary:
<summary>

Recommended Actions:
- action 1
- action 2
- action 3
- action 4
"""

        inputs = tokenizer(prompt, return_tensors="pt")

        with torch.no_grad():
            output = model.generate(
                **inputs,
                max_new_tokens=180,
                temperature=0.5,
                do_sample=True,
                top_p=0.85,
                repetition_penalty=1.15
            )

        response_text = tokenizer.decode(
            output[0][inputs["input_ids"].shape[-1]:],
            skip_special_tokens=True
        ).strip()

        return f"""
AI Summary & Recommended Actions

{response_text}

NOTE: These are AI-generated recommendations - use discretion before execution!
""".strip()

    except Exception as e:
        # FAIL-SAFE: monitoring must never break
        # print(e)
        return f"AI generation failed: {str(e)}"

